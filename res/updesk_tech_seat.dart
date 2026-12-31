// @LAYER: 화면(UPRO-D(기사) 안) | @PORT: 없음(→ 승인 창구 /api/updesk/seat/*) | @ROLE: 원격 자리 — [연결] 전에 자리 빌리기 · 다 차면 「대기 N」 창(5초마다 묻기 · 닫으면 빠짐) · 차례가 오면 "원격 연결이 가능합니다. 연결하시겠습니까?"(3분 · 남은 시간) · 한 계정 원격 1대 · 원격 창(remote_page)에서 계속 이어가기 묻기(화면이 뜬 뒤 15분(서버 값)·1분마다·10초) · 원격 끝나면 자리 반납 | @KEY: updeskTechSeat(isRemote) / UpdeskTechKeepAlive / updeskTechSeatRelease()
// 2026-12-10 강규진 주임(김주하 대표님 회의) — 결정 = docs/HANDOVER/결정_UPRO-D_다시구현_20261210.md (UHDPRO-AI-SERVER) ·
// 그림 = docs/preview/nexus_UPRO-D_다시구현_스케치_20261210.html 4번. 판단(몇 자리·몇 분)은 서버가 하고, 여기는 보여 주고 묻기만 한다.
// 증표는 원본처럼 이 PC 설정(access_token)에만 두고 기록·화면에 내보내지 않는다. 고객용 빌드에는 넣지 않는다(updesk_pro_patch 에서만).
// ★ 무료판 의도(대표님 12/10): 원격이 길어지면 1분마다 [승인]을 눌러야 하는 불편함은 일부러 둔 것 — 유료판에서 서버 값으로 끈다.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_hbb/common.dart';
import 'package:flutter_hbb/models/platform_model.dart';
import 'package:flutter_hbb/updesk_tech_login.dart';
import 'package:flutter_hbb/utils/http_service.dart' as http;

const String _seatKey = 'updesk-tech-seat'; // 자리를 받은 동안만 {ask_first, ask_every, answer} · 관리자 = {"admin":1}
const Duration _pollEvery = Duration(seconds: 5);

// 창이 이미 닫힌 뒤 늦게 온 타이머가 다시 그리려 해도 멈추지 않게
void _redraw(StateSetter setState) {
  try {
    setState(() {});
  } catch (_) {}
}

Future<Map<String, dynamic>?> _seatCall(String action) async {
  try {
    final url = await bind.mainGetApiServer();
    final headers = getHttpHeaders();
    headers['Content-Type'] = 'application/json';
    final resp = await http
        .post(Uri.parse('$url/api/updesk/seat/$action'), headers: headers, body: '{}')
        .timeout(const Duration(seconds: 10));
    final j = jsonDecode(utf8.decode(resp.bodyBytes));
    if (resp.statusCode == 401 || (j is Map && j['state'] == 'login')) return {'state': 'login'};
    if (resp.statusCode != 200 || j is! Map) return null;
    return Map<String, dynamic>.from(j);
  } catch (e) {
    debugPrint('updesk seat $action failed: ${e.runtimeType}');
    return null;
  }
}

Map<String, dynamic> _seatInfo() {
  try {
    final v = bind.mainGetLocalOption(key: _seatKey);
    if (v.isEmpty) return {};
    final j = jsonDecode(v);
    return j is Map ? Map<String, dynamic>.from(j) : {};
  } catch (_) {
    return {};
  }
}

bool _holding() => _seatInfo().isNotEmpty;

Future<void> _keep(Map<String, dynamic> j) async {
  final v = j['admin'] == true
      ? {'admin': 1}
      : {'ask_first': j['ask_first'], 'ask_every': j['ask_every'], 'answer': j['answer']};
  await bind.mainSetLocalOption(key: _seatKey, value: jsonEncode(v));
}

void _notice(String text) {
  gFFI.dialogManager.show<void>((setState, close, context) => CustomAlertDialog(
        title: const Text('UPRO-D(관리자)'),
        content: Text(text),
        actions: [dialogButton('확인', onPressed: () => close())],
        onCancel: () => close(),
      ));
}

/// [연결] — 원격 화면 연결(isRemote)은 자리를 새로 빌린다. 이미 자리가 있는 PC 의 파일 전송 등은 그 자리로.
/// 자리를 받으면 true(연결 진행) · 대기 취소·차례 놓침·오류면 false.
Future<bool> updeskTechSeat({required bool isRemote}) async {
  if (!isRemote && _holding()) return true;
  final j = await _seatCall('acquire');
  if (j == null) {
    _notice('원격 자리를 확인하지 못했습니다. 인터넷 연결을 확인하고 다시 눌러 주세요.');
    return false;
  }
  switch (j['state']) {
    case 'granted':
      await _keep(j);
      return true;
    case 'busy':
      _notice('${j['error'] ?? '이미 원격 중입니다. 지금 원격을 끝낸 뒤 연결해 주세요.'}');
      return false;
    case 'login':
      await gFFI.userModel.reset();
      await updeskTechEnsureLogin();
      return false;
    case 'queued':
    case 'offered':
      return await _waitInQueue(j);
  }
  return false;
}

/// 대기 창 — 5초마다 묻고 번호를 고친다. 차례가 오면 같은 창이 "연결하시겠습니까?" 로 바뀐다.
Future<bool> _waitInQueue(Map<String, dynamic> first) async {
  var cur = first;
  Timer? poll, tick;
  var granted = false;
  var leftAt = DateTime.now();
  void setLeft(Map<String, dynamic> j) {
    final left = (j['left'] is int) ? j['left'] as int : 180;
    leftAt = DateTime.now().add(Duration(seconds: left));
  }

  if (cur['state'] == 'offered') setLeft(cur);
  await gFFI.dialogManager.show<void>((setState, close, context) {
    poll ??= Timer.periodic(_pollEvery, (_) async {
      final j = await _seatCall('state');
      if (j == null) return; // 잠깐 끊김 — 다음에 다시(서버는 30초 넘게 못 들으면 대기에서 뺀다)
      if (j['state'] == 'offered' && cur['state'] != 'offered') setLeft(j);
      if (j['state'] == 'gone' || j['state'] == 'login') {
        cur = {'state': 'gone'};
      } else {
        cur = j;
      }
      _redraw(setState);
    });
    tick ??= Timer.periodic(const Duration(seconds: 1), (_) => _redraw(setState));
    final st = cur['state'];
    final left = leftAt.difference(DateTime.now()).inSeconds.clamp(0, 999).toInt();
    Widget body;
    List<Widget> actions;
    if (st == 'offered') {
      body = Column(mainAxisSize: MainAxisSize.min, children: [
        const Text('원격 연결이 가능합니다.\n연결하시겠습니까?',
            textAlign: TextAlign.center, style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700)),
        const SizedBox(height: 10),
        Text('${left ~/ 60}:${(left % 60).toString().padLeft(2, '0')} 안에 눌러 주세요 — 지나면 다음 분께 넘어갑니다',
            style: const TextStyle(color: Color(0xFFCC0000))),
      ]);
      actions = [
        dialogButton('취소', isOutline: true, onPressed: () => close()),
        dialogButton('연결', onPressed: () async {
          final j = await _seatCall('accept');
          if (j != null && j['state'] == 'granted') {
            await _keep(j);
            granted = true;
          } else {
            cur = {'state': 'gone'};
          }
          close();
        }),
      ];
    } else if (st == 'gone') {
      body = const Text('대기에서 빠졌습니다(차례가 지났거나 연결이 끊겼습니다). 다시 [연결]을 눌러 주세요.');
      actions = [dialogButton('확인', onPressed: () => close())];
    } else {
      final pos = cur['position'] is int ? cur['position'] as int : 1;
      body = Column(mainAxisSize: MainAxisSize.min, children: [
        const Text('지금 원격 자리가 모두 사용 중입니다'),
        const SizedBox(height: 10),
        Text('대기 $pos', style: const TextStyle(fontSize: 40, fontWeight: FontWeight.w900, color: Color(0xFF0057FF))),
        const SizedBox(height: 10),
        Text('앞에 ${pos - 1}명 · 자리가 나면 이 창에서 알려 드립니다\n프로그램을 닫으면 대기열에서 빠집니다', textAlign: TextAlign.center),
      ]);
      actions = [dialogButton('대기 취소', isOutline: true, onPressed: () => close())];
    }
    return CustomAlertDialog(title: const Text('UPRO-D(관리자)'), content: body, actions: actions, onCancel: () => close());
  }, tag: 'updesk-tech-queue');
  poll?.cancel();
  tick?.cancel();
  if (!granted) unawaited(_seatCall('leave'));
  return granted;
}

/// 원격 끝 — 자리 반납(서버가 대기 1번에게 차례를 준다). 파일 전송 창이 닫힐 때는 부르지 않는다(원격 화면 창만).
Future<void> updeskTechSeatRelease() async {
  if (!_holding()) return;
  final admin = _seatInfo()['admin'] != null;
  await bind.mainSetLocalOption(key: _seatKey, value: '');
  if (!admin) await _seatCall('release');
}

/// 원격 창 안 계속 이어가기 — 화면이 뜨고 ask_first 초 뒤 "원격을 계속 이어가시겠습니까?"(answer 초) → [승인]이면 ask_every 초 뒤 또.
/// 무응답·[끝내기]·서버가 자리를 이미 회수(gone) = 원격을 닫는다(닫히면 remote_page 가 자리 반납). 관리자는 묻지 않는다.
class UpdeskTechKeepAlive {
  UpdeskTechKeepAlive(this.dialogManager, this.peerId, this._waitingFirstImage);
  final OverlayDialogManager dialogManager;
  final String peerId;
  final bool Function() _waitingFirstImage; // 원격 화면이 아직 안 떴으면 참
  Timer? _next;
  bool _closed = false;

  /// 처음 묻는 시각은 원격 화면이 뜬 뒤부터 센다(12/22 강규진 주임 — 창이 열리고 비밀번호 넣는 시간은 빼고).
  /// 화면이 connect_grace 초 안에 안 떠도 그때부터는 센다 — 서버는 그만큼만 자리를 더 기다린다.
  /// 옛 승인 창구(connect_grace 없음)면 예전처럼 창이 열릴 때부터 센다.
  void start() {
    final s = _seatInfo();
    if (s.isEmpty || s['admin'] != null) return;
    final first = s['ask_first'] is int ? s['ask_first'] as int : 600;
    final grace = s['connect_grace'] is int ? s['connect_grace'] as int : 0;
    void arm() {
      if (!_closed) _next = Timer(Duration(seconds: first), _ask);
    }

    if (grace <= 0 || !_waitingFirstImage()) {
      arm();
      return;
    }
    final began = DateTime.now();
    _next = Timer.periodic(const Duration(seconds: 1), (t) {
      if (_closed) {
        t.cancel();
        return;
      }
      if (!_waitingFirstImage() || DateTime.now().difference(began).inSeconds >= grace) {
        t.cancel();
        arm();
      }
    });
  }

  void stop() {
    _closed = true;
    _next?.cancel();
  }

  Future<void> _ask() async {
    if (_closed) return;
    final s = _seatInfo();
    final every = s['ask_every'] is int ? s['ask_every'] as int : 60;
    final answer = s['answer'] is int ? s['answer'] as int : 10;
    final until = DateTime.now().add(Duration(seconds: answer));
    var approved = false;
    Timer? tick;
    await dialogManager.show<void>((setState, close, context) {
      tick ??= Timer.periodic(const Duration(milliseconds: 250), (_) {
        if (DateTime.now().isAfter(until)) {
          tick?.cancel();
          close();
        } else {
          _redraw(setState);
        }
      });
      final left = until.difference(DateTime.now()).inSeconds.clamp(0, 99).toInt();
      return CustomAlertDialog(
        title: const Text('UPRO-D(관리자) · 원격 중'),
        content: Column(mainAxisSize: MainAxisSize.min, children: [
          const Text('원격을 계속 이어가시겠습니까?', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700)),
          const SizedBox(height: 10),
          Text('0:${left.toString().padLeft(2, '0')} 안에 누르지 않으면 원격이 끝납니다',
              style: const TextStyle(color: Color(0xFFCC0000))),
        ]),
        actions: [
          dialogButton('끝내기', isOutline: true, onPressed: () => close()),
          dialogButton('승인', onPressed: () {
            approved = true;
            close();
          }),
        ],
        onCancel: () => close(),
      );
    }, tag: 'updesk-tech-keepalive');
    tick?.cancel();
    if (_closed) return;
    if (approved) {
      final j = await _seatCall('renew');
      if (j != null && j['state'] == 'ok') {
        _next = Timer(Duration(seconds: every), _ask);
        return;
      }
      if (j == null) {
        // 잠깐 끊김 — 한 번 더 묻는다(서버는 1분+10초+여유 안에 못 들으면 자리를 회수한다)
        _next = Timer(Duration(seconds: every), _ask);
        return;
      }
    }
    _closed = true;
    closeConnection(id: peerId);
  }
}
