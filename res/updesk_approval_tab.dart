// @LAYER: 화면(기사용 UP-Desk Pro) | @PORT: 없음 | @ROLE: 새 PC 승인 — 누르면 PC 목록 자리에 승인 목록(대기·승인됨·만료 · 승인/거절/연결/취소 · 등록 안 된 기사 PC 안내) | @KEY: UpdeskApprovalPane
// 2026-12-02 강규진 주임 결정: C안(프로그램 안 승인 탭) · 기사 확인 = 서버 PC 에 등록된 기사 PC(아이디·비밀번호 없음) · 우리 쪽에서 기간은 안 바꿈.
// 서버를 직접 부르지 않는다 — 알맹이(src/updesk_approval.rs)가 PC 열쇠로 서명해 묻고, 이 화면은 알맹이에서 읽기·부탁만 한다.
// "✔ 승인" 단추·공용 도구 = updesk_approval_button.dart
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_hbb/common.dart';
import 'package:flutter_hbb/common/widgets/updesk_approval_button.dart';
import 'package:flutter_hbb/models/platform_model.dart';

/// PC 목록 자리에 들어가는 승인 목록.
class UpdeskApprovalPane extends StatefulWidget {
  const UpdeskApprovalPane({Key? key}) : super(key: key);
  @override
  State<UpdeskApprovalPane> createState() => _UpdeskApprovalPaneState();
}

class _UpdeskApprovalPaneState extends State<UpdeskApprovalPane> {
  static const _filters = ['pending', 'approved', 'expired'];
  static const _labels = {'pending': '대기', 'approved': '승인됨', 'expired': '만료'};
  Timer? _timer;
  String _filter = 'pending';
  Map<String, dynamic> _data = const {'state': 'loading'};
  final Map<String, int> _counts = {};
  final Set<String> _busy = {};
  String _myId = '';

  @override
  void initState() {
    super.initState();
    bind.mainGetMyId().then((v) {
      if (mounted) setState(() => _myId = v);
    });
    _read();
    _timer = Timer.periodic(const Duration(seconds: 3), (_) => _read());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  void _read() {
    if (!mounted) return;
    setState(() {
      for (final f in _filters) {
        final m = updeskReadJson('$kUpdeskListKey$f');
        final items = m['items'];
        if (items is List) _counts[f] = items.length;
        if (f == _filter) _data = m;
      }
    });
  }

  Future<void> _decide(String action, String target) async {
    if (_busy.contains(target)) return;
    if (action == 'cancel' || action == 'reject') {
      final ok = await _confirm(action == 'cancel'
          ? '$target 의 승인을 취소할까요?\n취소하면 다시 승인해야 연결됩니다.'
          : '$target 를 거절할까요?');
      if (ok != true) return;
    }
    setState(() => _busy.add(target));
    await bind.mainSetCommon(key: kUpdeskDecideKey, value: '$action:$target');
    // 알맹이가 서버 답을 받을 때까지 잠깐씩 본다(최대 약 12초).
    String result = 'loading';
    for (var i = 0; i < 24 && result == 'loading'; i++) {
      await Future.delayed(const Duration(milliseconds: 500));
      result =
          (updeskReadJson(kUpdeskDecideResultKey)['state'] ?? '').toString();
    }
    if (!mounted) return;
    setState(() => _busy.remove(target));
    const done = {
      'approve': '승인했습니다',
      'reject': '거절했습니다',
      'cancel': '승인을 취소했습니다'
    };
    const fail = {
      'unregistered': '이 PC 는 기사 PC 로 등록되지 않았습니다',
      'not_found': '목록에 없는 PC 입니다(이미 처리됐을 수 있음)',
      'key_mismatch': '이 PC 확인에 실패했습니다',
      'bad_request': '요청이 올바르지 않습니다',
    };
    showToast(result == 'ok'
        ? (done[action] ?? '처리했습니다')
        : (fail[result] ?? '승인 서버에 닿지 않습니다. 잠시 뒤 다시 해 주세요'));
    await bind.mainSetCommon(key: kUpdeskRefreshKey, value: '');
    _read();
  }

  Future<bool?> _confirm(String text) => showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          content: Text(text, style: const TextStyle(height: 1.5)),
          actions: [
            TextButton(
                onPressed: () => Navigator.pop(ctx, false),
                child: const Text('아니요')),
            TextButton(
                onPressed: () => Navigator.pop(ctx, true),
                child: const Text('예', style: TextStyle(color: kUpdeskRed))),
          ],
        ),
      );

  @override
  Widget build(BuildContext context) {
    final state = (_data['state'] ?? '').toString();
    switch (state) {
      case 'ok':
        return _listView(context);
      case 'unregistered':
        return _notice(context, '등록되지 않은 PC입니다',
            '승인 목록은 등록된 기사 PC 에서만 열립니다.\n이 PC 를 쓰려면 아래 ID 를 담당자에게 알려 주세요.',
            showId: true);
      case 'key_mismatch':
        return _notice(
            context, '이 PC 확인에 실패했습니다', '프로그램을 다시 켜 보시고, 계속되면 담당자에게 알려 주세요.',
            showId: true);
      case 'loading':
        return const Center(child: CircularProgressIndicator());
      default:
        return _notice(context, '승인 서버에 닿지 않습니다', '잠시 뒤 자동으로 다시 확인합니다.');
    }
  }

  Widget _notice(BuildContext context, String title, String body,
      {bool showId = false}) {
    final textColor = Theme.of(context).textTheme.titleLarge?.color;
    return Center(
      child: Container(
        width: 340,
        padding: const EdgeInsets.all(18),
        decoration: BoxDecoration(
            border: Border.all(color: Theme.of(context).dividerColor),
            borderRadius: BorderRadius.circular(12)),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(title,
                style: TextStyle(
                    color: textColor,
                    fontSize: 15,
                    fontWeight: FontWeight.w800)),
            const SizedBox(height: 6),
            Text(body,
                textAlign: TextAlign.center,
                style: TextStyle(
                    color: textColor?.withOpacity(0.7),
                    fontSize: 12,
                    height: 1.5)),
            if (showId && _myId.isNotEmpty) ...[
              const SizedBox(height: 12),
              SelectableText('이 PC 의 ID · $_myId',
                  style: TextStyle(
                      color: textColor,
                      fontSize: 17,
                      fontWeight: FontWeight.w700)),
            ],
          ],
        ),
      ),
    );
  }

  Widget _listView(BuildContext context) {
    final textColor = Theme.of(context).textTheme.titleLarge?.color;
    final sub = textColor?.withOpacity(0.6);
    final items = (_data['items'] is List)
        ? (_data['items'] as List).whereType<Map>().toList()
        : <Map>[];
    Widget chip(String f) {
      final sel = f == _filter;
      final n = _counts[f];
      return Padding(
        padding: const EdgeInsets.only(right: 6),
        child: InkWell(
          borderRadius: BorderRadius.circular(12),
          onTap: () {
            setState(() => _filter = f);
            _read();
          },
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
            decoration: BoxDecoration(
                color: sel ? const Color(0xFF14213D) : null,
                border: Border.all(
                    color: sel
                        ? const Color(0xFF14213D)
                        : Theme.of(context).dividerColor),
                borderRadius: BorderRadius.circular(12)),
            child: Text('${_labels[f]}${n == null ? '' : ' $n'}',
                style:
                    TextStyle(color: sel ? Colors.white : sub, fontSize: 11.5)),
          ),
        ),
      );
    }

    Widget btn(String label, VoidCallback? onTap, {bool solid = false}) =>
        Padding(
          padding: const EdgeInsets.only(left: 4),
          child: TextButton(
            style: TextButton.styleFrom(
                minimumSize: const Size(0, 26),
                padding: const EdgeInsets.symmetric(horizontal: 10),
                backgroundColor: solid ? kUpdeskRed : null,
                foregroundColor: solid ? Colors.white : textColor,
                side: solid
                    ? null
                    : BorderSide(color: Theme.of(context).dividerColor),
                shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(5))),
            onPressed: onTap,
            child: Text(label, style: const TextStyle(fontSize: 11.5)),
          ),
        );

    Widget row(Map it) {
      final id = (it['id'] ?? '').toString();
      final p = it['period_months'];
      final period = (p is int && p > 0) ? '$p개월' : '-';
      final busy = _busy.contains(id);
      final String when;
      final List<Widget> actions;
      switch (_filter) {
        case 'pending':
          when = '처음 켠 때 ${updeskDate(it['first_seen'], time: true)} · $period';
          actions = [
            btn('승인', busy ? null : () => _decide('approve', id), solid: true),
            btn('거절', busy ? null : () => _decide('reject', id)),
          ];
          break;
        case 'approved':
          when =
              '승인 ${updeskDate(it['approved_at'])} · $period · ${updeskDate(it['expires_at'])}까지';
          actions = [
            btn('연결', () => connect(context, id)),
            btn('취소', busy ? null : () => _decide('cancel', id)),
          ];
          break;
        default:
          when = '끝난 날 ${updeskDate(it['expires_at'])} · $period';
          actions = const [];
      }
      return Container(
        padding: const EdgeInsets.symmetric(vertical: 7),
        decoration: BoxDecoration(
            border: Border(
                bottom: BorderSide(color: Theme.of(context).dividerColor))),
        child: Row(
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  SelectableText(id,
                      style: TextStyle(
                          color: textColor,
                          fontSize: 14,
                          fontWeight: FontWeight.w700)),
                  Text(when, style: TextStyle(color: sub, fontSize: 11)),
                ],
              ),
            ),
            ...actions,
          ],
        ),
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Text('이 PC: ', style: TextStyle(color: sub, fontSize: 11.5)),
            const Text('등록된 기사 PC ✓',
                style: TextStyle(
                    color: Color(0xFF0E7A4B),
                    fontSize: 11.5,
                    fontWeight: FontWeight.w700)),
            const Spacer(),
            InkWell(
              onTap: () async {
                await bind.mainSetCommon(key: kUpdeskRefreshKey, value: '');
                Future.delayed(const Duration(milliseconds: 800), _read);
              },
              child: const Text('새로 고침 ⟳',
                  style: TextStyle(color: Color(0xFF2F6FD8), fontSize: 11.5)),
            ),
          ],
        ),
        const SizedBox(height: 6),
        Row(children: _filters.map(chip).toList()),
        const SizedBox(height: 6),
        Expanded(
          child: items.isEmpty
              ? Center(
                  child: Text('${_labels[_filter]} 목록이 비어 있습니다',
                      style: TextStyle(color: sub, fontSize: 12)))
              : ListView(children: items.map(row).toList()),
        ),
      ],
    );
  }
}
