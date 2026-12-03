# OK Info Channel — NexPanel Module (API 2)

Official NexPanel module (`id: info_channel`) that adds a **Dashboard quick-publish widget**, a dedicated **Modules → Info Channel** page, automatic catalog refresh on new content, and a live 3-slide broadcast MPEG-TS info channel:

- **Dashboard Widget:** Edit and publish TV announcements or refresh the slide cache directly from the NexPanel Dashboard.
- **Auto-Refresh on New Content (`events: ["content"]`):** Whenever new movies or series episodes are added, Slides 2 & 3 automatically clear cache and refresh.
- **Slide 1:** Personalised account status (username, expiry date, days remaining, max connections) + custom TV announcement.
- **Slide 2:** Latest 10 Movies added (live 5×2 Netflix-style poster grid with ratings & categories).
- **Slide 3:** Latest 10 Series Episodes added (live 5×2 poster grid with `SxxExx` badges).

## Requirements on the Main server
- NexPanel `v1.2.142+` (Module API 2).
- `python3`, `python3-pil` (`Pillow`), `ffmpeg` (for encoding the cached 24s MPEG-TS cycle and looping with monotonic PTS).
- Uses only NexPanel's official **Module SDK** (`/api/module_sdk/info_channel/sql`) — zero direct DB passwords or system file access.

## Installation / Update in NexPanel
1. Go to **System → Modules → Install module** (or click **Update** on the existing module).
2. Paste the GitHub repository URL: `https://github.com/Mafy87/nexpanel-info-channel`.
3. Review the safety report and confirm with your admin password.
4. Set your Info Channel (#1) stream source to `module://info_channel/stream`.
5. Manage announcements directly from the **Dashboard widget** or from **Modules → Info Channel**.
