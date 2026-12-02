// @LAYER: 화면(기사용 UP-Desk Pro) | @PORT: 없음 | @ROLE: 새 PC 승인 — 목록 아이콘 줄 끝 "✔ 승인" 단추(대기 숫자) + 승인 화면 공용 도구(알맹이에서 읽기·날짜 글) | @KEY: updeskApprovalOpen / UpdeskApprovalTabButton / updeskReadJson
// updesk_approval_tab.dart 에서 나눈 파일(1파일 300줄 안팎 규칙). 서버를 직접 부르지 않는다 — 알맹이(src/updesk_approval.rs)에서 읽기만.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_hbb/models/platform_model.dart';

/// 승인 목록이 열려 있는지. 다른 목록 아이콘을 누르면 닫힌다(peer_tab_page 패치).
final updeskApprovalOpen = ValueNotifier<bool>(false);

const kUpdeskListKey = 'updesk-approval-list-';
const kUpdeskDecideKey = 'updesk-approval-decide';
const kUpdeskDecideResultKey = 'updesk-approval-decide-result';
const kUpdeskRefreshKey = 'updesk-approval-refresh';
const kUpdeskRed = Color(0xFFCC0000);

Map<String, dynamic> updeskReadJson(String key) {
  try {
    final v = jsonDecode(bind.mainGetCommonSync(key: key));
    return v is Map<String, dynamic> ? v : const {'state': 'bad_reply'};
  } catch (_) {
    return const {'state': 'bad_reply'};
  }
}

String _two(int n) => n.toString().padLeft(2, '0');

String updeskDate(dynamic unix, {bool time = false}) {
  if (unix is! int || unix <= 0) return '-';
  final d = DateTime.fromMillisecondsSinceEpoch(unix * 1000).toLocal();
  final s = '${d.year}-${_two(d.month)}-${_two(d.day)}';
  return time ? '$s ${_two(d.hour)}:${_two(d.minute)}' : s;
}

/// 목록 아이콘 줄 끝의 "✔ 승인" 단추. 승인 서버를 안 쓰는 빌드면 아예 안 보인다.
class UpdeskApprovalTabButton extends StatefulWidget {
  const UpdeskApprovalTabButton({Key? key}) : super(key: key);
  @override
  State<UpdeskApprovalTabButton> createState() =>
      _UpdeskApprovalTabButtonState();
}

class _UpdeskApprovalTabButtonState extends State<UpdeskApprovalTabButton> {
  Timer? _timer;
  String _state = 'disabled';
  int _pending = 0;

  @override
  void initState() {
    super.initState();
    _read();
    _timer = Timer.periodic(const Duration(seconds: 10), (_) => _read());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  void _read() {
    final m = updeskReadJson('${kUpdeskListKey}pending');
    if (!mounted) return;
    final items = m['items'];
    setState(() {
      _state = (m['state'] ?? '').toString();
      _pending = items is List ? items.length : 0;
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_state == 'disabled') return const SizedBox.shrink();
    return ValueListenableBuilder<bool>(
      valueListenable: updeskApprovalOpen,
      builder: (context, open, _) => Tooltip(
        message: '새 PC 승인',
        child: InkWell(
          borderRadius: BorderRadius.circular(7),
          onTap: () => updeskApprovalOpen.value = !open,
          child: Stack(
            clipBehavior: Clip.none,
            children: [
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                margin: const EdgeInsets.symmetric(horizontal: 4),
                decoration: BoxDecoration(
                    color: open ? kUpdeskRed : null,
                    border: Border.all(color: kUpdeskRed, width: 1.5),
                    borderRadius: BorderRadius.circular(7)),
                child: Text('✔ 승인',
                    style: TextStyle(
                        color: open ? Colors.white : kUpdeskRed,
                        fontWeight: FontWeight.w800,
                        fontSize: 12.5)),
              ),
              if (_state == 'ok' && _pending > 0)
                Positioned(
                  right: -2,
                  top: -7,
                  child: Container(
                    padding:
                        const EdgeInsets.symmetric(horizontal: 5, vertical: 1),
                    decoration: BoxDecoration(
                        color: kUpdeskRed,
                        borderRadius: BorderRadius.circular(9)),
                    child: Text('$_pending',
                        style: const TextStyle(
                            color: Colors.white,
                            fontSize: 10,
                            fontWeight: FontWeight.w800)),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
