import 'dart:typed_data';

import 'package:exif/exif.dart';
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
    this.accessDetail = '',
  });

  final int done;
  final int total;
  final int uploaded;
  final int skipped;
  final int failed;
  final String? lastError;

  /// True when Android only exposed "selected photos", not the whole gallery.
  final bool limitedAccess;

  /// What Android reported, for example "photo_manager=authorized, android=granted".
  final String accessDetail;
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

  /// Ask Android for PHOTO access only. The default request is photos + videos; because the
  /// app never declared video access, Android could not report "full access" and the scan
  /// stayed stuck on "selected photos only" even after the user chose "Always allow all".
  static const imageOnly = PermissionRequestOption(
    androidPermission: AndroidPermission(type: RequestType.image, mediaLocation: false),
  );

  /// Shows the system permission dialogs (no dialog if already granted).
  /// Returns true when photo access (full or "selected photos") is available.
  static Future<bool> requestPermissions() async {
    final photos = await PhotoManager.requestPermissionExtend(requestOption: imageOnly);
    // Optional: lets Android return GPS for photos. The scan still works without it.
    await Permission.accessMediaLocation.request();
    return photos.isAuth || photos == PermissionState.limited;
  }

  static Future<String> describeAccess(PermissionState state) async {
    String android;
    try {
      android = (await Permission.photos.status).name;
    } catch (_) {
      android = 'unknown';
    }
    return 'photo_manager=${state.name}, android=$android';
  }

  /// A plain-language report of what Android lets LifeCache read, to explain gaps between the
  /// Gallery app and the number of photos LifeCache can import.
  static Future<String> inspectLibrary() async {
    final state = await PhotoManager.requestPermissionExtend(requestOption: imageOnly);
    final access = state == PermissionState.limited
        ? 'selected photos only'
        : (state.isAuth ? 'full gallery' : 'none');
    final lines = <String>['Android access: $access'];
    try {
      final recent = await PhotoManager.getAssetPathList(type: RequestType.image, onlyAll: true);
      final recentCount = recent.isEmpty ? 0 : await recent.first.assetCountAsync;
      final folders = await PhotoManager.getAssetPathList(type: RequestType.image, hasAll: false);
      final entries = <MapEntry<String, int>>[];
      var sum = 0;
      for (final f in folders) {
        final c = await f.assetCountAsync;
        sum += c;
        entries.add(MapEntry(f.name, c));
      }
      entries.sort((a, b) => b.value.compareTo(a.value));
      final videos = await PhotoManager.getAssetPathList(type: RequestType.video, onlyAll: true);
      final videoCount = videos.isEmpty ? 0 : await videos.first.assetCountAsync;
      lines
        ..add('Photos stored on this phone: $recentCount')
        ..add('Videos stored on this phone: $videoCount (videos are not imported yet)')
        ..add('')
        ..add('Folders:');
      for (final e in entries.take(15)) {
        lines.add('- ${e.key}: ${e.value}');
      }
      if (sum > recentCount) {
        lines.add('\nNote: the folders hold more photos than the main list. The scan covers both.');
      }
    } catch (e) {
      lines.add('Could not read the library: $e');
    }
    lines.add(
      '\nIf your Gallery app shows far more photos than this, the extra ones are most likely '
      'stored only in the cloud (Google Photos or Samsung Cloud). Android does not let any app '
      'read those. Download them to the phone to include them.',
    );
    return lines.join('\n');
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

  /// The moment the photo was really taken, read from the original file's EXIF data.
  /// (The uploaded copy is downscaled and loses EXIF, so it is read here on the phone.)
  /// Returns null for files without EXIF, such as WhatsApp images and screenshots.
  Future<DateTime?> _exifTakenAt(AssetEntity asset) async {
    try {
      final mime = await asset.mimeTypeAsync;
      if (mime == null || !mime.toLowerCase().contains('jpeg')) return null;
      final original = await asset.originBytes;
      if (original == null) return null;
      final tags = await readExifFromBytes(original);
      final raw = (tags['EXIF DateTimeOriginal'] ?? tags['EXIF DateTimeDigitized'] ?? tags['Image DateTime'])
          ?.printable;
      if (raw == null) return null;
      final m = RegExp(r'^(\d{4}):(\d{2}):(\d{2})[ T](\d{2}):(\d{2}):(\d{2})').firstMatch(raw.trim());
      if (m == null) return null;
      final parts = List<int>.generate(6, (i) => int.parse(m.group(i + 1)!));
      if (parts[0] < 1990 || parts[1] < 1 || parts[1] > 12 || parts[2] < 1 || parts[2] > 31) return null;
      return DateTime(parts[0], parts[1], parts[2], parts[3], parts[4], parts[5]);
    } catch (_) {
      return null;
    }
  }

  /// Uploads one gallery photo with its REAL capture date and GPS (EXIF first, then the
  /// gallery's own date). Returns null on success, or a short error message.
  /// Used by the automatic scan and by the manual photo picker, so both give the same dates.
  Future<String?> uploadAsset(AssetEntity asset) async {
    try {
      final Uint8List? bytes = await asset.thumbnailDataWithSize(
        const ThumbnailSize(_maxEdge, _maxEdge),
        quality: 85,
      );
      if (bytes == null) return 'Could not read this photo from the gallery.';
      final title = await asset.titleAsync;
      final exifTime = await _exifTakenAt(asset);
      final latLng = await asset.latlngAsync();
      final lat = latLng?.latitude;
      final lng = latLng?.longitude;
      final hasGps = lat != null && lng != null && !(lat == 0 && lng == 0);

      Object? lastError;
      for (var attempt = 0; attempt < 2; attempt++) {
        try {
          final ok = await _api.uploadGalleryPhoto(
            bytes: bytes,
            fileName: _uploadName(title, asset.id),
            assetId: asset.id,
            takenAt: exifTime ?? asset.createDateTime,
            timeSource: exifTime != null ? 'device_exif' : 'gallery',
            latitude: hasGps ? lat : null,
            longitude: hasGps ? lng : null,
          );
          if (ok) return null;
        } catch (e) {
          lastError = e;
        }
      }
      final text = (lastError ?? 'Upload failed.').toString().replaceFirst('Exception: ', '');
      return text.length > 160 ? '${text.substring(0, 160)}...' : text;
    } catch (e) {
      return e.toString();
    }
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
    final permission = await PhotoManager.requestPermissionExtend(requestOption: imageOnly);
    final limited = permission == PermissionState.limited;
    final detail = await describeAccess(permission);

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
        accessDetail: detail,
      );
      onProgress(empty);
      return empty;
    }

    final album = albums.first;
    var total = await album.assetCountAsync;
    var processed = 0;
    var uploaded = 0;
    var skipped = 0;
    var failed = 0;
    var sinceSave = 0;
    String? lastError;
    final seenIds = <String>{};

    ScanProgress snapshot() => ScanProgress(
          done: processed,
          total: total,
          uploaded: uploaded,
          skipped: skipped,
          failed: failed,
          lastError: lastError,
          limitedAccess: limited,
          accessDetail: detail,
        );

    Future<void> persist() async {
      await prefs.setStringList(_uploadedKey, localDone.toList());
      sinceSave = 0;
    }

    onProgress(snapshot());

    /// Handles one page of assets. Returns false when the user cancelled.
    Future<bool> handlePage(List<AssetEntity> assets) async {
      // The server is the source of truth for what is already stored. Only if it cannot answer
      // (older backend) do we fall back to this phone's own memory of past uploads.
      Set<String> known;
      try {
        known = await _api.fetchKnownAssets(assets.map((a) => a.id).toList());
      } catch (_) {
        known = assets.map((a) => a.id).where(localDone.contains).toSet();
      }

      for (final asset in assets) {
        if (isCancelled?.call() ?? false) return false;
        processed++;

        if (known.contains(asset.id)) {
          skipped++;
          localDone.add(asset.id);
          onProgress(snapshot());
          continue;
        }

        final error = await uploadAsset(asset);
        if (error == null) {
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
          lastError = error;
        }
        onProgress(snapshot());
      }
      return true;
    }

    var cancelled = false;
    for (var page = 0; page * _pageSize < total && !cancelled; page++) {
      final assets = await album.getAssetListPaged(page: page, size: _pageSize);
      if (assets.isEmpty) break;
      seenIds.addAll(assets.map((a) => a.id));
      if (!await handlePage(assets)) cancelled = true;
    }

    // Safety net: if the individual folders hold photos that the main list did not return,
    // scan those too (photos already handled above are skipped by id).
    if (!cancelled) {
      final folders = await PhotoManager.getAssetPathList(
        type: RequestType.image,
        hasAll: false,
        filterOption: filter,
      );
      var folderTotal = 0;
      for (final f in folders) {
        folderTotal += await f.assetCountAsync;
      }
      if (folderTotal > seenIds.length) {
        for (final folder in folders) {
          final count = await folder.assetCountAsync;
          for (var page = 0; page * _pageSize < count && !cancelled; page++) {
            final assets = await folder.getAssetListPaged(page: page, size: _pageSize);
            if (assets.isEmpty) break;
            final extra = assets.where((a) => seenIds.add(a.id)).toList();
            if (extra.isEmpty) continue;
            total += extra.length;
            if (!await handlePage(extra)) cancelled = true;
          }
          if (cancelled) break;
        }
      }
    }

    await persist();
    onBatchUploaded?.call(uploaded);
    return snapshot();
  }
}
