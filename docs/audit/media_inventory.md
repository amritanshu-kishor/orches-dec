# Media Inventory

Audited via `scripts/dataset_integrity_check.py` and `scripts/dataset_audit.py`.

## 1. Summary

- **Total files in `dataset/media/`:** **88**
  - Images (`.jpg`): **60**
  - Videos (`.mp4`): **28**
- **Ads in `ads.sqlite`:** **221** total (`207` campaign, `14` peer)
  - Ads with `media_path`: **213**
  - Ads without `media_path` (text-only): **8**
- **Broken / missing references:** **0**
- **Path traversal / unsafe references:** **0**
- **Unreferenced files on disk:** **0** (100% of the 88 files are referenced by `ads.sqlite`)

## 2. Multi-Asset (Carousel) Ads

Six ads store multiple newline-separated (`\n`) image paths in `ads.media_path`:

| `ad_id` | Asset Count | Brand / Folder |
| --- | --- | --- |
| `ad_33` | 8 | `media/dailyobjects/` |
| `ad_36` | 8 | `media/dailyobjects/` |
| `ad_153` | 8 | `media/dailyobjects/` |
| `ad_103` | 3 | `media/chagee/` |
| `ad_104` | 3 | `media/chagee/` |
| `ad_106` | 3 | `media/chagee/` |

All Stage 1+ media loaders must split `ads.media_path` on `\n`, strip whitespace, and validate each path with a safe root-containment check inside `dataset/`.

## 3. Video Segment Metrics Alignment

- `video_segment_metrics.sqlite` contains **594** rows.
- Every row joins cleanly (`0` orphans) to `delivery_report.delivery_id` and `ads.ad_id`.
- Timestamps (`segment_start_ms`, `segment_end_ms`) are measured from the start of the linked `.mp4` video.
