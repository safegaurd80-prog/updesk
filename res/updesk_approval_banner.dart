// @LAYER: 화면(고객용 UP-Desk) | @PORT: 없음 | @ROLE: 새 PC 승인 — 고객 홈 화면 ID 위 안내 칸(기간 고르기 1·3·6·12개월 · 처음 1개월 → 승인 요청 / 승인 대기 / 기간 끝남 / 거절) · 승인됐거나 승인 서버를 안 쓰는 빌드면 아무것도 안 그린다 | @KEY: UpdeskApprovalBanner
// 2026-12-02 강규진 주임 결정: 기간은 고객 PC 에서 고름 · 처음 1개월 · 미리 알림 없음 · 우리 쪽에서 기간 안 바꿈.
// 상태는 알맹이(src/updesk_approval.rs)가 15초마다 서버에 묻고, 이 화면은 3초마다 알맹이에서 읽기만 한다(서버를 직접 부르지 않음).
import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_hbb/models/platform_model.dart';

const _kStatusKey = 'updesk-approval-status';
const _kRequestKey = 'updesk-approval-request';
const _kPeriods = [1, 3, 6, 12];

class UpdeskApprovalBanner extends StatefulWidget {
  /// 칸이 생기거나 사라져 창 높이를 다시 맞춰야 할 때 부른다.
  final VoidCallback? onLayoutChanged;
  const UpdeskApprovalBanner({Key? key, this.onLayoutChanged})
      : super(key: key);

  @override
  State<UpdeskApprovalBanner> createState() => _UpdeskApprovalBannerState();
}

class _UpdeskApprovalBannerState extends State<UpdeskApprovalBanner> {
  Timer? _timer;
  Map<String, dynamic> _s = const {'state': 'disabled'};
  int _period = 1; // 처음 골라져 있는 기간 = 1개월(주임님 12/02)
  bool _choosing = false; // 기간이 끝났거나 거절된 뒤 "다시 승인 요청"을 눌렀을 때
  bool _sending = false;

  @override
  void initState() {
    super.initState();
    _read();
    _timer = Timer.periodic(const Duration(seconds: 3), (_) => _read());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  String get _state => (_s['state'] ?? '').toString();

  void _read() {
    Map<String, dynamic> next;
    try {
      final raw = bind.mainGetCommonSync(key: _kStatusKey);
      final v = jsonDecode(raw);
      next = v is Map<String, dynamic> ? v : const {'state': 'bad_reply'};
    } catch (_) {
      next = const {'state': 'bad_reply'};
    }
    if (!mounted) return;
    final before = _kind();
    final nextState = (next['state'] ?? '').toString();
    setState(() {
      _s = next;
      if (nextState == 'pending' || nextState == 'approved') {
        _choosing = false;
        _sending = false;
      }
    });
    if (before != _kind()) {
      widget.onLayoutChanged?.call();
    }
  }

  /// 화면에 무엇을 그리는지(높이가 바뀌는 때만 창을 다시 맞추려고).
  String _kind() {
    switch (_state) {
      case 'none':
        return 'choose';
      case 'expired':
      case 'rejected':
        return _choosing ? 'choose' : _state;
      case 'pending':
      case 'key_mismatch':
        return _state;
      default:
        return 'hidden'; // disabled·approved·loading·unreachable 등 = 지금 화면 그대로
    }
  }

  Future<void> _request() async {
    if (_sending) return;
    setState(() => _sending = true);
    await bind.mainSetCommon(key: _kRequestKey, value: '$_period');
    Future.delayed(const Duration(milliseconds: 1500), _read);
    // 답이 끝내 안 오면 단추를 다시 살린다(끊김·시간 초과).
    Future.delayed(const Duration(seconds: 15), () {
      if (mounted && _sending) setState(() => _sending = false);
    });
  }

  @override
  Widget build(BuildContext context) {
    switch (_kind()) {
      case 'choose':
        return _chooseCard(context);
      case 'pending':
        final p = _s['period_months'];
        return _band(
          context,
          tone: _Tone.wait,
          title: '승인 대기 중',
          body: '상담 기사에게 ID를 알려 주시면,\n바로 승인해 드립니다.',
          foot: (p is int && p > 0) ? '요청한 기간 · $p개월' : null,
        );
      case 'expired':
        return _band(context,
            tone: _Tone.stop,
            title: '승인 기간이 끝났습니다',
            body: '다시 승인을 받아야\n원격지원을 받을 수 있습니다.',
            action: '다시 승인 요청');
      case 'rejected':
        return _band(context,
            tone: _Tone.stop,
            title: '승인되지 않았습니다',
            body: '고객센터로 문의해 주세요.',
            action: '다시 승인 요청');
      case 'key_mismatch':
        return _band(context,
            tone: _Tone.stop,
            title: '이 PC 확인에 실패했습니다',
            body: '프로그램을 다시 켜 보시고,\n계속되면 고객센터로 문의해 주세요.');
      default:
        return const SizedBox.shrink();
    }
  }

  Widget _band(BuildContext context,
      {required _Tone tone,
      required String title,
      required String body,
      String? foot,
      String? action}) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    final c = tone.colors(dark);
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.fromLTRB(16, 10, 16, 0),
      padding: const EdgeInsets.fromLTRB(12, 9, 12, 10),
      decoration: BoxDecoration(
          color: c.bg,
          border: Border.all(color: c.line),
          borderRadius: BorderRadius.circular(9)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title,
              style: TextStyle(
                  color: c.title, fontWeight: FontWeight.w800, fontSize: 14)),
          const SizedBox(height: 2),
          Text(body,
              style: TextStyle(color: c.text, fontSize: 12, height: 1.5)),
          if (foot != null)
            Padding(
              padding: const EdgeInsets.only(top: 5),
              child:
                  Text(foot, style: TextStyle(color: c.text, fontSize: 11.5)),
            ),
          if (action != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: SizedBox(
                width: double.infinity,
                child: TextButton(
                  style: TextButton.styleFrom(
                      backgroundColor: const Color(0xFFCC0000),
                      foregroundColor: Colors.white,
                      padding: const EdgeInsets.symmetric(vertical: 8),
                      shape: RoundedRectangleBorder(
                          borderRadius: BorderRadius.circular(6))),
                  onPressed: () {
                    setState(() => _choosing = true);
                    widget.onLayoutChanged?.call();
                  },
                  child: Text(action,
                      style: const TextStyle(
                          fontWeight: FontWeight.w700, fontSize: 12.5)),
                ),
              ),
            ),
        ],
      ),
    );
  }

  Widget _chooseCard(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    final textColor = Theme.of(context).textTheme.titleLarge?.color;
    final line = dark ? const Color(0xFF3A3B40) : const Color(0xFFD6D8DC);
    Widget chip(int p) {
      final sel = p == _period;
      return Expanded(
        child: Padding(
          padding: const EdgeInsets.all(3),
          child: InkWell(
            borderRadius: BorderRadius.circular(8),
            onTap: _sending ? null : () => setState(() => _period = p),
            child: Container(
              alignment: Alignment.center,
              padding: const EdgeInsets.symmetric(vertical: 9),
              decoration: BoxDecoration(
                  color: sel
                      ? const Color(0xFFCC0000).withOpacity(dark ? 0.16 : 0.08)
                      : null,
                  border: Border.all(
                      color: sel ? const Color(0xFFCC0000) : line,
                      width: sel ? 1.5 : 1),
                  borderRadius: BorderRadius.circular(8)),
              child: Text('$p개월',
                  style: TextStyle(
                      color: textColor,
                      fontWeight: sel ? FontWeight.w800 : FontWeight.w600,
                      fontSize: 13.5)),
            ),
          ),
        ),
      );
    }

    return Container(
      width: double.infinity,
      margin: const EdgeInsets.fromLTRB(16, 10, 16, 0),
      padding: const EdgeInsets.fromLTRB(11, 11, 11, 11),
      decoration: BoxDecoration(
          color: dark ? const Color(0xFF232428) : Colors.white,
          border: Border.all(color: line),
          borderRadius: BorderRadius.circular(11)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('승인 유효기간 선택',
              style: TextStyle(
                  color: textColor, fontWeight: FontWeight.w800, fontSize: 15)),
          const SizedBox(height: 4),
          Text('고른 기간 동안은 다시 승인받지 않고\n원격지원을 받을 수 있습니다.',
              style: TextStyle(
                  color: textColor?.withOpacity(0.75),
                  fontSize: 12,
                  height: 1.5)),
          const SizedBox(height: 8),
          Row(children: [chip(_kPeriods[0]), chip(_kPeriods[1])]),
          Row(children: [chip(_kPeriods[2]), chip(_kPeriods[3])]),
          const SizedBox(height: 8),
          SizedBox(
            width: double.infinity,
            child: TextButton(
              style: TextButton.styleFrom(
                  backgroundColor: const Color(0xFFCC0000),
                  foregroundColor: Colors.white,
                  disabledBackgroundColor:
                      const Color(0xFFCC0000).withOpacity(0.5),
                  padding: const EdgeInsets.symmetric(vertical: 10),
                  shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(8))),
              onPressed: _sending ? null : _request,
              child: Text(_sending ? '요청 보내는 중…' : '승인 요청',
                  style: const TextStyle(
                      fontWeight: FontWeight.w800, fontSize: 14)),
            ),
          ),
        ],
      ),
    );
  }
}

class _ToneColors {
  final Color bg, line, title, text;
  const _ToneColors(this.bg, this.line, this.title, this.text);
}

enum _Tone {
  wait,
  stop;

  _ToneColors colors(bool dark) {
    switch (this) {
      case _Tone.wait:
        return dark
            ? const _ToneColors(Color(0x1FFFB547), Color(0x61FFB547),
                Color(0xFFFFB547), Color(0xFFE9C98F))
            : const _ToneColors(Color(0xFFFFF4E0), Color(0xFFF1CF8E),
                Color(0xFF8A5200), Color(0xFF8A5200));
      case _Tone.stop:
        return dark
            ? const _ToneColors(Color(0x21E51B2B), Color(0x73E51B2B),
                Color(0xFFFF6B74), Color(0xFFF0B5B9))
            : const _ToneColors(Color(0xFFFDECEE), Color(0xFFF1A5AB),
                Color(0xFFB3141F), Color(0xFF7A1A22));
    }
  }
}
