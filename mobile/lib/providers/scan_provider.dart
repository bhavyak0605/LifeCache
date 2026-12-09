import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../services/gallery_scanner.dart';
import 'app_providers.dart';

enum ScanPhase { idle, scanning, done, cancelled, permissionDenied, offline, error }

class ScanState {
  const ScanState({
    this.phase = ScanPhase.idle,
    this.done = 0,
    this.total = 0,
    this.uploaded = 0,
    this.skipped = 0,
    this.failed = 0,
    this.message,
    this.limitedAccess = false,
    this.accessDetail = '',
  });

  final ScanPhase phase;
  final int done;
  final int total;
  final int uploaded;
  final int skipped;
  final int failed;
  final String? message;
  final bool limitedAccess;
  final String accessDetail;

  bool get isScanning => phase == ScanPhase.scanning;
  double? get fraction => total > 0 ? (done / total).clamp(0.0, 1.0) : null;

  ScanState copyWith({
    ScanPhase? phase,
    int? done,
    int? total,
    int? uploaded,
    int? skipped,
    int? failed,
    String? message,
    bool? limitedAccess,
    String? accessDetail,
  }) {
    return ScanState(
      phase: phase ?? this.phase,
      done: done ?? this.done,
      total: total ?? this.total,
      uploaded: uploaded ?? this.uploaded,
      skipped: skipped ?? this.skipped,
      failed: failed ?? this.failed,
      message: message,
      limitedAccess: limitedAccess ?? this.limitedAccess,
      accessDetail: accessDetail ?? this.accessDetail,
    );
  }
}

/// Real total of stored memories (the list endpoint only returns 200 items).
final memoryCountProvider = FutureProvider<int>((ref) async {
  return ref.watch(apiServiceProvider).fetchMemoryCount();
});

class ScanNotifier extends StateNotifier<ScanState> {
  ScanNotifier(this._ref) : super(const ScanState());

  final Ref _ref;
  bool _running = false;
  bool _cancel = false;

  /// Called from onboarding / the Home button: asks for permission, then scans.
  /// Returns false when photo access was not granted.
  Future<bool> enableAndStart({int? daysBack}) async {
    final granted = await GalleryScanner.requestPermissions();
    if (!granted) {
      if (mounted) state = const ScanState(phase: ScanPhase.permissionDenied);
      return false;
    }
    await GalleryScanner.setScanEnabled(true);
    unawaited(start(daysBack: daysBack, rebuildEvents: true));
    return true;
  }

  /// Removes failed leftovers on the server, then scans again.
  Future<void> retryFailed() async {
    try {
      await _ref.read(apiServiceProvider).deleteFailedMemories();
    } catch (_) {
      // Older server without this endpoint: the scan below still works.
    }
    _ref.invalidate(memoryCountProvider);
    await enableAndStart();
  }

  /// Called when Home opens: continues scanning new photos if the user already allowed it.
  Future<void> autoStartIfEnabled() async {
    if (_running) return;
    if (!await GalleryScanner.isScanEnabled()) return;
    await start();
  }

  void cancel() => _cancel = true;

  Future<void> start({int? daysBack, bool rebuildEvents = false}) async {
    if (_running) return;
    _running = true;
    _cancel = false;
    if (mounted) state = const ScanState(phase: ScanPhase.scanning);

    try {
      final api = _ref.read(apiServiceProvider);
      try {
        await api.checkHealth();
      } catch (_) {
        if (mounted) state = const ScanState(phase: ScanPhase.offline);
        return;
      }

      // Failed items hold no usable data (they are only leftovers of earlier errors), so remove
      // them first. The scan below re-uploads whatever is still in the gallery.
      try {
        await api.deleteFailedMemories();
        _ref.invalidate(memoryCountProvider);
      } catch (_) {
        // Older server without this endpoint: nothing to clean up.
      }

      // No dialog if access is already granted.
      if (!await GalleryScanner.requestPermissions()) {
        if (mounted) state = const ScanState(phase: ScanPhase.permissionDenied);
        return;
      }

      final result = await GalleryScanner(api).scan(
        daysBack: daysBack,
        isCancelled: () => _cancel,
        onProgress: (p) {
          if (!mounted) return;
          state = ScanState(
            phase: ScanPhase.scanning,
            done: p.done,
            total: p.total,
            uploaded: p.uploaded,
            skipped: p.skipped,
            failed: p.failed,
            message: p.lastError,
            limitedAccess: p.limitedAccess,
            accessDetail: p.accessDetail,
          );
        },
        onBatchUploaded: (_) => _ref.invalidate(memoryCountProvider),
      );

      // Group everything that was added into events once, at the end.
      if (result.uploaded > 0 || (rebuildEvents && result.total > 0)) {
        try {
          await _ref.read(eventsProvider.notifier).reconstruct();
        } catch (_) {
          // Event reconstruction can be re-run later from the Events screen.
        }
      }
      _ref.invalidate(memoryCountProvider);

      if (mounted) {
        state = ScanState(
          phase: _cancel ? ScanPhase.cancelled : ScanPhase.done,
          done: result.done,
          total: result.total,
          uploaded: result.uploaded,
          skipped: result.skipped,
          failed: result.failed,
          message: result.lastError,
          limitedAccess: result.limitedAccess,
          accessDetail: result.accessDetail,
        );
      }
    } catch (e) {
      if (mounted) state = ScanState(phase: ScanPhase.error, message: '$e');
    } finally {
      _running = false;
    }
  }
}

final scanProvider = StateNotifierProvider<ScanNotifier, ScanState>((ref) {
  return ScanNotifier(ref);
});
