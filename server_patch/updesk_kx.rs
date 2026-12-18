// @LAYER: 서비스(중계 서버 hbbs 안) | @PORT: 21116 | @ROLE: 연결 첫 인사(암호 열쇠 나누기) — 로그인한 UPRO-D(관리자)는 증표를 보내기 전에 서버가 먼저 암호 열쇠를 주기를 기다린다. 공개판 hbbs 에는 이 인사가 없어 「Failed to secure tcp: deadline has elapsed」로 끊겼다 | @KEY: accept(framed, sk)
//! 2026-12-16 강규진 주임 승인(②안 — 중계 서버가 인사하게).
//! 순서: 손님이 먼저 말하면(옛 프로그램·로그인 안 함) 그대로 암호 없이 · 1초 동안 조용하면 서버가 먼저
//! 열쇠(서버 서명)를 보내고, 손님이 봉인한 공용 열쇠를 돌려주면 그때부터 이 연결을 암호로 주고받는다.
//! 열쇠 방식 = 원본 프로그램의 옛 방식(version 0 — 한 열쇠로 양쪽, 보낼 때마다 번호 +1).
//! 손님 프로그램 쪽 짝 = src/common.rs key_exchange · hbb_common stream.rs set_negotiated_key(0 → set_key).
//! 열쇠·증표는 기록에 쓰지 않는다.
use hbb_common::{
    bytes::{Bytes, BytesMut},
    bytes_codec::BytesCodec,
    futures_util::{SinkExt, StreamExt},
    log,
    protobuf::Message as _,
    rendezvous_proto::*,
    tcp::Encrypt,
    timeout,
    tokio::net::TcpStream,
    tokio_util::codec::Framed,
};
use sodiumoxide::crypto::{box_, secretbox::Key, sign};

/// 손님이 먼저 말하는지 기다리는 시간 — 옛 프로그램은 연결 즉시 보내므로 1초면 넉넉하다.
const QUIET_MS: u64 = 1_000;
/// 열쇠를 보낸 뒤 답을 기다리는 시간.
const REPLY_MS: u64 = 10_000;

pub enum Kx {
    /// 손님이 먼저 보낸 첫 글(암호 없음) — 그대로 처리한다.
    Plain(Option<BytesMut>),
    /// 인사 끝 — 이 열쇠로 받고(번호 따로) 보낸다(번호 따로).
    Secured(Key),
    /// 인사가 어긋남(가짜 답·끊김) — 연결을 닫는다(반쯤 암호인 채로 이어가지 않게).
    Close,
}

pub async fn accept(framed: &mut Framed<TcpStream, BytesCodec>, sk: Option<&sign::SecretKey>) -> Kx {
    let first = timeout(QUIET_MS, framed.next()).await;
    let Some(sk) = sk else {
        // 서버 비밀 열쇠가 없으면 인사를 못 한다 — 원래대로.
        return match first {
            Ok(Some(Ok(b))) => Kx::Plain(Some(b)),
            Ok(_) => Kx::Close,
            Err(_) => Kx::Plain(None),
        };
    };
    match first {
        Ok(Some(Ok(b))) => return Kx::Plain(Some(b)),
        Ok(_) => return Kx::Close,
        Err(_) => {} // 조용함 → 서버가 먼저 인사
    }
    let (our_pk, our_sk) = box_::gen_keypair();
    let mut out = RendezvousMessage::new();
    out.set_key_exchange(KeyExchange {
        keys: vec![sign::sign(&our_pk.0, sk).into()],
        ..Default::default()
    });
    let Ok(bytes) = out.write_to_bytes() else {
        return Kx::Close;
    };
    if framed.send(Bytes::from(bytes)).await.is_err() {
        return Kx::Close;
    }
    let b = match timeout(REPLY_MS, framed.next()).await {
        Ok(Some(Ok(b))) => b,
        _ => return Kx::Close,
    };
    match RendezvousMessage::parse_from_bytes(&b).map(|m| m.union) {
        Ok(Some(rendezvous_message::Union::KeyExchange(ex))) => {
            if ex.keys.len() != 2 {
                log::warn!("updesk kx: bad reply ({} keys)", ex.keys.len());
                return Kx::Close;
            }
            match Encrypt::decode(&ex.keys[1], &ex.keys[0], &our_sk) {
                Ok(key) => Kx::Secured(key),
                Err(_) => {
                    log::warn!("updesk kx: sealed key did not open");
                    Kx::Close
                }
            }
        }
        // 인사를 모르는 손님이 늦게 말한 경우 — 그 글을 암호 없이 처리한다(손님은 모르는 글 하나를 버린다).
        Ok(_) => Kx::Plain(Some(b)),
        Err(_) => Kx::Close,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use hbb_common::tokio::{self, net::TcpListener};

    /// 손님 프로그램(src/common.rs key_exchange · version 0)과 같은 순서로 인사해 본다.
    async fn client_side(addr: std::net::SocketAddr, rs_pk: sign::PublicKey, speak_first: bool) -> Vec<u8> {
        let s = TcpStream::connect(addr).await.unwrap();
        let mut f = Framed::new(s, BytesCodec::new());
        let mut enc: Option<Encrypt> = None;
        if speak_first {
            let mut m = RendezvousMessage::new();
            m.set_test_nat_request(TestNatRequest::default());
            f.send(Bytes::from(m.write_to_bytes().unwrap())).await.unwrap();
        } else {
            let b = f.next().await.unwrap().unwrap();
            let m = RendezvousMessage::parse_from_bytes(&b).unwrap();
            let Some(rendezvous_message::Union::KeyExchange(ex)) = m.union else { panic!("no kx") };
            let their = sign::verify(&ex.keys[0], &rs_pk).expect("server signature");
            assert_eq!(their[31] & 0x80, 0, "client would demand signed params");
            let mut pk = [0u8; 32];
            pk.copy_from_slice(&their);
            let (our_pk, our_sk) = box_::gen_keypair();
            let key = sodiumoxide::crypto::secretbox::gen_key();
            let sealed = box_::seal(&key.0, &box_::Nonce([0u8; box_::NONCEBYTES]), &box_::PublicKey(pk), &our_sk);
            let mut m = RendezvousMessage::new();
            m.set_key_exchange(KeyExchange { keys: vec![our_pk.0.to_vec().into(), sealed.into()], ..Default::default() });
            f.send(Bytes::from(m.write_to_bytes().unwrap())).await.unwrap();
            let mut e = Encrypt::new(key);
            f.send(Bytes::from(e.enc(b"hello"))).await.unwrap();
            enc = Some(e);
        }
        let mut b = f.next().await.unwrap().unwrap();
        if let Some(e) = enc.as_mut() {
            e.dec(&mut b).unwrap();
        }
        b.to_vec()
    }

    async fn run(speak_first: bool) -> Vec<u8> {
        let (pk, sk) = sign::gen_keypair();
        let l = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = l.local_addr().unwrap();
        let srv = tokio::spawn(async move {
            let (s, _) = l.accept().await.unwrap();
            let mut f = Framed::new(s, BytesCodec::new());
            match accept(&mut f, Some(&sk)).await {
                Kx::Secured(key) => {
                    let mut rx = Encrypt::new(key.clone());
                    let mut b = f.next().await.unwrap().unwrap();
                    rx.dec(&mut b).unwrap();
                    assert_eq!(&b[..], b"hello");
                    let mut tx = Encrypt::new(key);
                    f.send(Bytes::from(tx.enc(b"secured"))).await.unwrap();
                }
                Kx::Plain(Some(_)) => f.send(Bytes::from_static(b"plain")).await.unwrap(),
                _ => panic!("unexpected"),
            }
        });
        let got = client_side(addr, pk, speak_first).await;
        srv.await.unwrap();
        got
    }

    #[tokio::test]
    async fn logged_in_client_gets_encrypted_channel() {
        assert_eq!(run(false).await, b"secured");
    }

    #[tokio::test]
    async fn old_client_speaking_first_stays_plain() {
        assert_eq!(run(true).await, b"plain");
    }

    #[tokio::test]
    async fn forged_reply_closes() {
        let (_pk, sk) = sign::gen_keypair();
        let l = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = l.local_addr().unwrap();
        let c = tokio::spawn(async move {
            let s = TcpStream::connect(addr).await.unwrap();
            let mut f = Framed::new(s, BytesCodec::new());
            let _ = f.next().await; // 서버 열쇠
            let mut m = RendezvousMessage::new();
            m.set_key_exchange(KeyExchange { keys: vec![vec![1u8; 32].into(), vec![2u8; 48].into()], ..Default::default() });
            f.send(Bytes::from(m.write_to_bytes().unwrap())).await.unwrap();
        });
        let (s, _) = l.accept().await.unwrap();
        let mut f = Framed::new(s, BytesCodec::new());
        assert!(matches!(accept(&mut f, Some(&sk)).await, Kx::Close));
        c.await.unwrap();
    }
}
