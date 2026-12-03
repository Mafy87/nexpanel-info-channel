# OK Info Channel — NexPanel Module

Official NexPanel module (`id: info_channel`) that adds a dedicated **Modules → Info Channel** page in the panel to manage TV announcements and generate a live 3-slide broadcast MPEG-TS info channel:

- **Slide 1:** Personalised account status (username, expiry date, days remaining, max connections) + custom TV announcement editable right from the panel UI.
- **Slide 2:** Latest 10 Movies added (live 5×2 Netflix-style poster grid with ratings & categories).
- **Slide 3:** Latest 10 Series Episodes added (live 5×2 poster grid with `SxxExx` badges).

## Requirements on the Main server
- `python3`, `python3-pil` (`Pillow`), `ffmpeg` (for encoding the cached 24s MPEG-TS cycle and looping with monotonic PTS).
- Uses only NexPanel's official **Module SDK** (`/api/module_sdk/info_channel/sql`) — zero direct DB passwords or system file access.

## Installation in NexPanel
1. Go to **System → Modules → Install module**.
2. Upload `ok-info-channel-v1.0.0.zip` **or** paste the GitHub repository URL (`https://github.com/Mafy87/nexpanel-info-channel`).
3. Review the safety report and confirm with your admin password.
4. Open **Modules → Info Channel** to edit announcements, preview all 3 slides live, and copy the stream URL for your Info Channel.
