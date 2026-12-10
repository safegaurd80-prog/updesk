// @LAYER: 화면(UPRO-D(기사) 안) | @PORT: 없음(→ 승인 창구 /api/*) | @ROLE: 기사 로그인(NEXUS 아이디 · 12/10) — 켤 때마다 지난 로그인 지우고 로그인 창 · 로그인 중 1분마다 살아 있음 신호(끝났다고 하면 로그아웃 → 로그인 창) · 로그인 안 하고 연결 누르면 로그인 창 · 닫을 때 로그아웃 | @KEY: updeskTechLoginStart() / updeskTechEnsureLogin() / updeskTechLogoutOnExit()
// 2026-12-09 강규진 주임(대표님 피드백) — 그림 docs/preview/nexus_UP-Desk_기사용_켤때로그인창_20261209.html (UHDPRO-AI-SERVER).
// 로그인 창 자체는 원본 것(loginDialog)을 쓴다 — 서버가 보낸 안내 글("다른 PC 에서 사용 중" 등)을 그대로 보여 준다.
// 증표는 원본처럼 이 PC 설정(access_token)에만 두고, 기록·화면에 내보내지 않는다. 고객용 빌드에는 넣지 않는다(updesk_pro_patch 에서만).
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_hbb/common.dart';
import 'package:flutter_hbb/common/widgets/login.dart';
import 'package:flutter_hbb/models/platform_model.dart';
import 'package:flutter_hbb/utils/http_service.dart' as http;

const Duration _beatEvery = Duration(seconds: 60); // 서버는 3분 동안 신호가 없으면 로그아웃
Timer? _beat;
bool _asking = false;

bool _loggedIn() => bind.mainGetLocalOption(key: 'access_token').isNotEmpty;

/// 프로그램 켤 때(main 창) — 지난 로그인을 지우고, 화면이 뜨면 로그인 창을 띄운다.
Future<void> updeskTechLoginStart() async {
  await gFFI.userModel.reset();
  await bind.mainSetLocalOption(key: 'updesk-tech-seat', value: ''); // 지난번 원격 자리 표시는 지운다(갑자기 꺼졌던 경우)
  _beat?.cancel();
  _beat = Timer.periodic(_beatEvery, (_) => _beatOnce());
  Timer(const Duration(milliseconds: 1500), () => _ask());
}

/// 연결 단추 — 로그인 안 돼 있으면 로그인 창부터. 로그인하면 true.
Future<bool> updeskTechEnsureLogin() async {
  if (_loggedIn()) return true;
  await _ask();
  return _loggedIn();
}

Future<void> _ask() async {
  if (_asking || _loggedIn()) return;
  _asking = true;
  try {
    await loginDialog();
  } catch (e) {
    debugPrint('updesk tech login dialog failed: $e');
  } finally {
    _asking = false;
  }
}

Future<void> _beatOnce() async {
  if (!_loggedIn()) return;
  try {
    final url = await bind.mainGetApiServer();
    final headers = getHttpHeaders();
    headers['Content-Type'] = 'application/json';
    final resp = await http
        .post(Uri.parse('$url/api/currentUser'),
            headers: headers,
            body: jsonEncode({'id': await bind.mainGetMyId(), 'uuid': await bind.mainGetUuid()}))
        .timeout(const Duration(seconds: 10));
    if (resp.statusCode == 401) {
      // 다른 PC 에서 로그인 · 본사가 끊기/로그인 풀기 · 오래 신호 없음 — 이 PC 로그인을 지우고 다시 묻는다
      await gFFI.userModel.reset();
      unawaited(_ask());
    }
  } catch (e) {
    // 인터넷이 잠깐 끊김 — 그대로 두고 다음 신호에서 다시(서버가 3분 넘게 못 받으면 그쪽에서 끝낸다)
    debugPrint('updesk tech heartbeat failed: $e');
  }
}

/// 프로그램을 닫을 때 — 서버에 로그아웃을 알리고 이 PC 로그인도 지운다(2초 안에 못 하면 그냥 닫는다).
Future<void> updeskTechLogoutOnExit() async {
  _beat?.cancel();
  if (!_loggedIn()) return;
  try {
    final url = await bind.mainGetApiServer();
    final headers = getHttpHeaders();
    headers['Content-Type'] = 'application/json';
    await http
        .post(Uri.parse('$url/api/logout'), headers: headers, body: '{}')
        .timeout(const Duration(seconds: 2));
  } catch (e) {
    debugPrint('updesk tech logout failed: $e');
  }
  try {
    await gFFI.userModel.reset();
  } catch (_) {}
}
