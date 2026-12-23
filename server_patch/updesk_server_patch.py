# @LAYER: 도구 | @PORT: 없음(빌드 — Dockerfile.hbbs 안) | @ROLE: 공식 중계 서버(rustdesk-server) 원본에 새 PC 승인 문지기(updesk_gate.rs)를 붙인다 — 연결 두 자리(구멍 뚫기 요청·중계 요청)에서 승인 안 된 고객 PC ID 거절 + 기사 계정 문지기(updesk_tech_gate.rs · 12/09)가 연결하는 쪽 로그인 증표 확인 · 연결 첫 인사(updesk_kx.rs · 12/16 — 로그인한 관리자용이 기다리는 암호 열쇠 나누기)를 붙인다 | @KEY: python3 /patch/updesk_server_patch.py (원본 폴더에서)
# 2026-12-02 강규진 주임 승인(대표님 동의). 원본이 바뀌어 고칠 자리가 정확히 한 번 안 보이면 멈춘다(엉뚱한 곳을 고치지 않게).
import pathlib, shutil, sys

HERE = pathlib.Path(__file__).resolve().parent


def edit(path, pairs):
    p = pathlib.Path(path); s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        c = s.count(old)
        assert c == 1, f"{path}: 기대 문자열이 {c}회 발견됨(원본이 바뀐 듯) → {old[:60]!r}"
        s = s.replace(old, new)
    p.write_text(s, encoding="utf-8"); print("server patched", path, len(pairs))


def main(root="."):
    root = pathlib.Path(root)
    shutil.copyfile(HERE / "updesk_gate.rs", root / "src/updesk_gate.rs")
    shutil.copyfile(HERE / "updesk_tech_gate.rs", root / "src/updesk_tech_gate.rs")
    shutil.copyfile(HERE / "updesk_kx.rs", root / "src/updesk_kx.rs")
    edit(root / "src/lib.rs", [("mod database;\n", "mod database;\nmod updesk_gate;\nmod updesk_tech_gate;\nmod updesk_kx;\n")])
    edit(root / "src/rendezvous_server.rs", [
        # ① 구멍 뚫기 요청(TCP·UDP·웹소켓 모두 이 함수로 온다) — 대상 PC 가 있고 켜져 있을 때 승인 확인
        ("            // record punch hole request (from addr -> peer id/peer_addr)\n",
         "            // 고객 PC 승인 → 기사 계정 로그인(12/09) 순서. 둘 다 따로 켜고 끈다.\n"
         "            let updesk_reason = match crate::updesk_gate::refuse(&id).await {\n"
         "                Some(r) => Some(r),\n"
         "                None => crate::updesk_tech_gate::refuse(&id, &ph.token).await,\n"
         "            };\n"
         "            if let Some(reason) = updesk_reason {\n"
         "                let mut msg_out = RendezvousMessage::new();\n"
         "                msg_out.set_punch_hole_response(PunchHoleResponse {\n"
         "                    other_failure: reason.to_owned(),\n"
         "                    ..Default::default()\n"
         "                });\n"
         "                return Ok((msg_out, None));\n"
         "            }\n"
         "            // record punch hole request (from addr -> peer id/peer_addr)\n"),
        # ② 중계 요청 — 대상 PC 에 전달하기 전에 승인 확인, 아니면 요청한 쪽에 거절 글
        ("                    if let Some(peer) = self.pm.get_in_memory(&rf.id).await {\n",
         "                    if let Some(peer) = self.pm.get_in_memory(&rf.id).await {\n"
         "                        let updesk_reason = match crate::updesk_gate::refuse(&rf.id).await {\n"
         "                            Some(r) => Some(r),\n"
         "                            None => crate::updesk_tech_gate::refuse(&rf.id, &rf.token).await,\n"
         "                        };\n"
         "                        if let Some(reason) = updesk_reason {\n"
         "                            let mut msg_out = RendezvousMessage::new();\n"
         "                            msg_out.set_relay_response(RelayResponse {\n"
         "                                refuse_reason: reason.to_owned(),\n"
         "                                ..Default::default()\n"
         "                            });\n"
         "                            self.send_to_tcp(msg_out, addr).await;\n"
         "                            return true;\n"
         "                        }\n"),
        # ③~⑤ 연결 첫 인사(암호 열쇠) — 2026-12-16 강규진 주임 승인. 로그인한 관리자용은 서버가 먼저 열쇠를 주길 기다린다
        #    (공개판엔 이 인사가 없어 「Failed to secure tcp: deadline has elapsed」). 받은 열쇠는 보내는 통로(Sink)에 같이 둔다.
        ("    TcpStream(TcpStreamSink),\n",
         "    TcpStream(TcpStreamSink, Option<hbb_common::tcp::Encrypt>),\n"),
        ("                    Sink::TcpStream(s) => {\n"
         "                        allow_err!(s.send(Bytes::from(bytes)).await);\n",
         "                    Sink::TcpStream(s, e) => {\n"
         "                        let bytes = match e.as_mut() {\n"
         "                            Some(e) => e.enc(&bytes),\n"
         "                            None => bytes,\n"
         "                        };\n"
         "                        allow_err!(s.send(Bytes::from(bytes)).await);\n"),
        ("            let (a, mut b) = framed.split();\n"
         "            sink = Some(Sink::TcpStream(a));\n"
         "            while let Ok(Some(Ok(bytes))) = timeout(30_000, b.next()).await {\n"
         "                if !self.handle_tcp(&bytes, &mut sink, addr, key, ws).await {\n"
         "                    break;\n"
         "                }\n"
         "            }\n",
         "            let (mut first, kx_key) = match crate::updesk_kx::accept(&mut framed, self.inner.sk.as_ref()).await {\n"
         "                crate::updesk_kx::Kx::Plain(b) => (b, None),\n"
         "                crate::updesk_kx::Kx::Secured(k) => (None, Some(k)),\n"
         "                crate::updesk_kx::Kx::Close => return Ok(()),\n"
         "            };\n"
         "            let mut rx = kx_key.clone().map(hbb_common::tcp::Encrypt::new);\n"
         "            let (a, mut b) = framed.split();\n"
         "            sink = Some(Sink::TcpStream(a, kx_key.map(hbb_common::tcp::Encrypt::new)));\n"
         "            loop {\n"
         "                let mut bytes = match first.take() {\n"
         "                    Some(b) => b,\n"
         "                    None => match timeout(30_000, b.next()).await {\n"
         "                        Ok(Some(Ok(b))) => b,\n"
         "                        _ => break,\n"
         "                    },\n"
         "                };\n"
         "                if let Some(rx) = rx.as_mut() {\n"
         "                    if rx.dec(&mut bytes).is_err() {\n"
         "                        log::warn!(\"updesk kx: decryption failed from {:?}\", addr);\n"
         "                        break;\n"
         "                    }\n"
         "                }\n"
         "                if !self.handle_tcp(&bytes, &mut sink, addr, key, ws).await {\n"
         "                    break;\n"
         "                }\n"
         "            }\n"),
    ])
    print("UP-Desk server approval patch OK")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
