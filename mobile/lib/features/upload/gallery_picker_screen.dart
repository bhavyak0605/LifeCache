import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:intl/intl.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:photo_manager/photo_manager.dart';

import '../../services/gallery_scanner.dart';

/// Lets the user choose photos straight from the gallery. Unlike the system picker, this keeps
/// each photo's real capture date and GPS, so imported photos land on the right day.
/// Pops with the chosen [AssetEntity] list.
class GalleryPickerScreen extends StatefulWidget {
  const GalleryPickerScreen({super.key});

  @override
  State<GalleryPickerScreen> createState() => _GalleryPickerScreenState();
}

class _GalleryPickerScreenState extends State<GalleryPickerScreen> {
  static const _pageSize = 90;

  final ScrollController _scroll = ScrollController();
  final List<AssetEntity> _assets = [];
  final Set<String> _selected = {};
  final Map<String, Future<Uint8List?>> _thumbs = {};

  AssetPathEntity? _album;
  int _total = 0;
  int _page = 0;
  bool _loading = true;
  bool _loadingMore = false;
  bool _limited = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _scroll.addListener(() {
      if (_scroll.position.pixels > _scroll.position.maxScrollExtent - 600) _loadMore();
    });
    _init();
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _init() async {
    final granted = await GalleryScanner.requestPermissions();
    if (!granted) {
      setState(() {
        _loading = false;
        _error = 'Photo access is needed to choose photos. Allow it in the app settings.';
      });
      return;
    }
    final state = await PhotoManager.requestPermissionExtend(requestOption: GalleryScanner.imageOnly);
    _limited = state == PermissionState.limited;

    const newestFirst = [OrderOption(type: OrderOptionType.createDate, asc: false)];
    final albums = await PhotoManager.getAssetPathList(
      type: RequestType.image,
      onlyAll: true,
      filterOption: FilterOptionGroup(orders: newestFirst),
    );
    if (albums.isEmpty) {
      setState(() {
        _loading = false;
        _error = 'No photos are visible to LifeCache.';
      });
      return;
    }
    _album = albums.first;
    _total = await _album!.assetCountAsync;
    await _loadMore();
    if (mounted) setState(() => _loading = false);
  }

  Future<void> _loadMore() async {
    final album = _album;
    if (album == null || _loadingMore || _assets.length >= _total) return;
    _loadingMore = true;
    final next = await album.getAssetListPaged(page: _page, size: _pageSize);
    _page++;
    if (mounted) setState(() => _assets.addAll(next));
    _loadingMore = false;
  }

  Future<Uint8List?> _thumb(AssetEntity asset) {
    return _thumbs.putIfAbsent(
      asset.id,
      () => asset.thumbnailDataWithSize(const ThumbnailSize(260, 260), quality: 70),
    );
  }

  void _toggle(AssetEntity asset) {
    setState(() {
      if (!_selected.remove(asset.id)) _selected.add(asset.id);
    });
  }

  void _done() {
    final chosen = _assets.where((a) => _selected.contains(a.id)).toList();
    Navigator.of(context).pop(chosen);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final dateFormat = DateFormat('d MMM y');

    return Scaffold(
      appBar: AppBar(
        title: Text(_selected.isEmpty ? 'Choose photos' : '${_selected.length} selected'),
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(
                  child: Padding(
                    padding: const EdgeInsets.all(24),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(_error!, textAlign: TextAlign.center),
                        const SizedBox(height: 12),
                        FilledButton.tonal(onPressed: openAppSettings, child: const Text('Open settings')),
                      ],
                    ),
                  ),
                )
              : Column(
                  children: [
                    if (_limited)
                      Container(
                        width: double.infinity,
                        color: scheme.secondaryContainer,
                        padding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
                        child: Row(
                          children: [
                            Expanded(
                              child: Text(
                                'Android is only showing the photos you selected earlier.',
                                style: theme.textTheme.bodySmall,
                              ),
                            ),
                            TextButton(onPressed: openAppSettings, child: const Text('Allow all')),
                          ],
                        ),
                      ),
                    Expanded(
                      child: GridView.builder(
                        controller: _scroll,
                        padding: const EdgeInsets.all(2),
                        gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
                          crossAxisCount: 3,
                          mainAxisSpacing: 2,
                          crossAxisSpacing: 2,
                        ),
                        itemCount: _assets.length,
                        itemBuilder: (context, index) {
                          final asset = _assets[index];
                          final selected = _selected.contains(asset.id);
                          return GestureDetector(
                            onTap: () => _toggle(asset),
                            child: Stack(
                              fit: StackFit.expand,
                              children: [
                                FutureBuilder<Uint8List?>(
                                  future: _thumb(asset),
                                  builder: (context, snap) {
                                    final bytes = snap.data;
                                    if (bytes == null) {
                                      return ColoredBox(color: scheme.surfaceContainerHighest);
                                    }
                                    return Image.memory(bytes, fit: BoxFit.cover, gaplessPlayback: true);
                                  },
                                ),
                                Positioned(
                                  left: 4,
                                  bottom: 4,
                                  child: Container(
                                    padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 2),
                                    decoration: BoxDecoration(
                                      color: Colors.black54,
                                      borderRadius: BorderRadius.circular(6),
                                    ),
                                    child: Text(
                                      dateFormat.format(asset.createDateTime),
                                      style: const TextStyle(color: Colors.white, fontSize: 10),
                                    ),
                                  ),
                                ),
                                if (selected)
                                  Container(
                                    color: scheme.primary.withValues(alpha: 0.35),
                                    alignment: Alignment.topRight,
                                    padding: const EdgeInsets.all(6),
                                    child: Icon(Icons.check_circle, color: scheme.primary),
                                  ),
                              ],
                            ),
                          );
                        },
                      ),
                    ),
                  ],
                ),
      bottomNavigationBar: _selected.isEmpty
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: FilledButton.icon(
                  onPressed: _done,
                  icon: const Icon(Icons.cloud_upload_outlined),
                  label: Text('Import ${_selected.length} photo(s)'),
                ),
              ),
            ),
    );
  }
}
