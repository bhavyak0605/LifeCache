import 'dart:typed_data';

import 'package:permission_handler/permission_handler.dart';
import 'package:photo_manager/photo_manager.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'lifecache_api_service.dart';

class ScanProgress {
  const ScanProgress({
    required this.done,
    required this.total,
    required this.uploaded,
    required this.skipped,
    required this.failed,
    this.lastError,
    this.limitedAccess = false,
  });

  final int done;
  final int total;
  final int uploaded;
  final int skipped;
  final int failed;
  final String? lastError;

  /// True when Android only exposed "selected photos", not the whole gallery.
  final bool limitedAccess;
}

/// Reads the phone gallery (only what the user granted access to) and sends each photo to
/// the LifeCache backend. The SERVER decides which photos it already has, so a rescan always
/// repairs gaps (for example after the server data was cleared).
class GalleryScanner {
  GalleryScanner(this._api);

  final LifeCacheApiService _api;

  static const _uploadedKey = 'lifecache_uploaded_asset_ids';
  static const _enabledKey = 'lifecache_gallery_scan_enabled';
  static const _pageSize = 40;
  static const _maxEdge = 1600;

  /// Shows the system permission dialogs (no dialog if already granted).
  /// Returns true when photo access (full or "selected photos") is available.
  static Future<bool> requestPermissions() async {
    final photos = await PhotoManager.requestPermissionExtend();
    // Optional: lets Android return GPS for photos. The scan still works without it.
    await Permission.accessMediaLocation.request();
    return photos.isAuth || photos == PermissionState.limited;
  }

  static Future<bool> isScanEnabled() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getBool(_enabledKey) ?? false;
  }

  static Future<void> setScanEnabled(bool enabled) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_enabledKey, enabled);
  }

  String _uploadName(String? title, String id) {
    final base = (title == null || title.trim().isEmpty) ? 'photo_$id' : title.trim();
    final dot = base.lastIndexOf('.');
    final stem = dot > 0 ? base.substring(0, dot) : base;
    final safe = stem.replaceAll(RegExp(r'[^A-Za-z0-9._-]'), '_');
    // Bytes are re-encoded as JPEG, so the extension must match.
    return '$safe.jpg';
  }

  /// Scans newest-first. By default the WHOLE gallery is covered; pass [daysBack] to limit it.
  /// [isCancelled] is polled between photos.
  Future<ScanProgress> scan({
    required void Function(ScanProgress) onProgress,
    bool Function()? isCancelled,
    int? daysBack,
    void Function(int uploadedSoFar)? onBatchUploaded,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    final localDone = (prefs.getStringList(_uploadedKey) ?? const <String>[]).toSet();
    final permission = await PhotoManager.requestPermissionExtend();
    final limited = permission == PermissionState.limited;

    const newestFirst = [OrderOption(type: OrderOptionType.createDate, asc: false)];
    final filter = daysBack == null
        ? FilterOptionGroup(orders: newestFirst)
        : FilterOptionGroup(
            createTimeCond: DateTimeCond(
              min: DateTime.now().subtract(Duration(days: daysBack)),
              max: DateTime.now().add(const Duration(days: 1)),
            ),
            orders: newestFirst,
          );

    final albums = await PhotoManager.getAssetPathList(
      type: RequestType.image,
      onlyAll: true,
      filterOption: filter,
    );
    if (albums.isEmpty) {
      final empty = ScanProgress(
        done: 0,
        total: 0,
        uploaded: 0,
        skipped: 0,
        failed: 0,
        limitedAccess: limited,
      );
      onProgress(empty);
      return empty;
    }

    final album = albums.first;
    final total = await album.assetCountAsync;
    var processed = 0;
    var uploaded = 0;
    var skipped = 0;
    var failed = 0;
    var sinceSave = 0;
    String? lastError;

    ScanProgress snapshot() => ScanProgress(
          done: processed,
          total: total,
          uploaded: uploaded,
          skipped: skipped,
          failed: failed,
          lastError: lastError,
          limitedAccess: limited,
        );

    Future<void> persist() async {
      await prefs.setStringList(_uploadedKey, localDone.toList());
      sinceSave = 0;
    }

    onProgress(snapshot());

    pages:
    for (var page = 0; page * _pageSize < total; page++) {
      final assets = await album.getAssetListPaged(page: page, size: _pageSize);
      if (assets.isEmpty) break;

      // The server is the source of truth for what is already stored. Only if it cannot answer
      // (older backend) do we fall back to this phone's own memory of past uploads.
      Set<String> known;
      try {
        known = await _api.fetchKnownAssets(assets.map((a) => a.id).toList());
      } catch (_) {
        known = assets.map((a) => a.id).where(localDone.contains).toSet();
      }

      for (final asset in assets) {
        if (isCancelled?.call() ?? false) break pages;
        processed++;

        if (known.contains(asset.id)) {
          skipped++;
          localDone.add(asset.id);
          onProgress(snapshot());
          continue;
        }

        var ok = false;
        try {
          final Uint8List? bytes = await asset.thumbnailDataWithSize(
            const ThumbnailSize(_maxEdge, _maxEdge),
            quality: 85,
          );
          if (bytes == null) {
            throw Exception('Could not read this photo from the gallery.');
          }
          final title = await asset.titleAsync;
          final latLng = await asset.latlngAsync();
          final lat = latLng?.latitude;
          final lng = latLng?.longitude;
          final hasGps = lat != null && lng != null && !(lat == 0 && lng == 0);

          Object? attemptError;
          for (var attempt = 0; attempt < 2 && !ok; attempt++) {
            try {
              ok = await _api.uploadGalleryPhoto(
                bytes: bytes,
                fileName: _uploadName(title, asset.id),
                assetId: asset.id,
                takenAt: asset.createDateTime,
                latitude: hasGps ? lat : null,
                longitude: hasGps ? lng : null,
              );
            } catch (e) {
              attemptError = e;
            }
          }
          if (!ok && attemptError != null) throw attemptError;
        } catch (e) {
          ok = false;
          final text = e.toString().replaceFirst('Exception: ', '');
          lastError = text.length > 160 ? '${text.substring(0, 160)}...' : text;
        }

        if (ok) {
          localDone.add(asset.id);
          uploaded++;
          sinceSave++;
          if (sinceSave >= 10) {
            await persist();
            onBatchUploaded?.call(uploaded);
          }
        } else {
          // Not marked as done, so the next scan retries it.
          failed++;
        }
        onProgress(snapshot());
      }
    }

    await persist();
    onBatchUploaded?.call(uploaded);
    return snapshot();
  }
}
