# MusicCut 1.10.1

## Downloads and covers

Drag audio files or ZIPs from Explorer onto the player. Drag a track row or the body of a waveform to the player or the Player button to copy its current trim. Drag rows in the queue to reorder. You can minimize the editor while keeping the player visible. The player saves its position during playback and does not start automatically.

Open **Player → Downloads** to search local tracks from previous downloads and the current and legacy MusicCut download folders. Select tracks across albums with Ctrl or Shift and choose **Add to queue**. Double-click a track to play it. **Remove** only changes the queue. **Recycle…** in Downloads asks before sending selected files to the Windows Recycle Bin. Tracks on the current timeline and entries inside ZIPs are protected. History remains available.

Click the player artwork or drop a JPG, PNG or WebP to change it. **Save with cover** writes a separate copy. The **…** menu saves just the image or restores the original. When importing links, click the thumbnail to pick artwork or right-click a row to set one cover for the selected tracks.

Whole tracks in common tagged formats keep their audio packets. WebM Opus and Vorbis are remuxed to Opus and Ogg when adding artwork. Compressed cuts follow packet boundaries. WAV and FLAC cuts use sample boundaries. Some players ignore cover tags in WAV files.

## Music player
Open Player next to Undo and Redo. Add local files, use Add timeline to copy the edited sequence, or click To player below the track list for a single trimmed track. In History, select tracks with Ctrl or Shift and click Add to player. With no individual selection this adds all available tracks from the highlighted download, including completed ZIPs. Identical files with the same trim points appear once. The queue and the editor keep independent copies of the trim points. Removing a song from the queue leaves your original file, timeline and download history intact.

Double-click a song to play it. Drag the progress bar to seek. Left and Right seek five seconds and Ctrl+Left or Ctrl+Right skip tracks. Repeat cycles through off, all tracks and one track. Shuffle changes the listening order. The player uses the editor's transition setting and its own volume. Closing the player window keeps audio playing. Reopen it from the header or stop playback in the editor. Starting a timeline preview pauses the player. The queue, position and player settings are saved locally on exit. MusicCut never starts playback automatically when reopened.

Hover over a button, option, slider or track and press Space to use it. On the rest of the player, Space toggles playback. Editable fields accept normal spaces. Ctrl+C copies selected titles and Ctrl+Shift+C copies available source links in the queue.

## Timeline and source links
Opening MusicCut normally restores the latest timeline with its order and exact trim points. On the first upgrade from 1.9.6, the latest completed download opens if its destination included the timeline. Recovery reads the local files without downloading them again. Clear timeline starts an empty session and Ctrl+Z brings the tracks back. Your original files stay on disk.

History shows the number of tracks currently on the timeline. Add to timeline imports only missing selections. Show on timeline selects a track already in the editor. Select a download to copy its source link, or select individual rows to copy their links in order. Ctrl+Shift+C copies links and Ctrl+C copies track names. These shortcuts also work on rows in the import window and editor. A manually opened file may have no source link.

## SoundCloud and TikTok
Paste a public SoundCloud track or set, or share an individual TikTok video. MusicCut also handles short links that redirect to supported pages. Only the service's public download formats are used. Posts with downloads disabled, private items, login requirements and protected media are unsupported. For TikTok the audio comes from the downloadable video, so it matches the clip length. The video is temporary. In Original mode FFmpeg copies the audio without re-encoding. Only import media you have permission to save.

The Windows launcher removes older, inactive MusicCut runtimes after the new editor window opens. It skips busy folders, unrecognized files and links. Downloads, projects, history, preferences and other copies of the portable EXE stay in place.

## Track names and covers
After analysis, one selected track gets an editable Artist - Title name. Albums and playlists use numbered names by default, with a preview of the first selected file. Choose Auto to reset a manual edit. A literal name belongs to that download only. Patterns containing {title} or {num} can be reused. Resuming a queue keeps its original names.

Use Copy title on a row in Import from link. You can also right-click a row or press Ctrl+C in the import list, download history or editor. History can copy multiple titles, one per line. The editor reads the embedded title and falls back to the filename without its extension.

New downloads include square front artwork when available. MusicCut checks track and album images and can fall back to the video thumbnail. Artwork support varies by player, especially for WAV. Original keeps the audio packets unchanged and uses Ogg (.opus or .ogg) instead of WebM when embedding Opus or Vorbis artwork. MP3 export keeps the cover on a single cut or when the album and artist tags match across a mix.

Timeline preview uses one Windows audio device with an adjustable crossfade (default 8 ms, range 0–500 ms, capped at half of each adjacent clip) at joins. Select Transition next to Fit before starting playback. Zero disables overlap. Preview is 48 kHz stereo. Exports and source files retain their existing timing and formats.

## Save location
Use Save location on the main window or in the link dialog to select the MusicCut library. The default is Music/MusicCut. New albums go to Downloads under a readable album name. ZIP files go to Downloads too. Enable Ask each time to select another location for individual jobs. The export and project dialogs start in Exports and Projects. ImportedAudio holds extracted ZIP sources needed by projects. Existing files and queues retain their paths. Internal settings, history records and partial downloads stay in the local application data directory.

## Download history
Click History on the main window or choose Download history in Import from link. Search by artist, album or track and filter by status. Select tracks with Ctrl or Shift, then add them to the timeline or copy them into the current library. Double-click a track for details. Closing or canceling a download keeps completed tracks and recoverable partial transfers under %LOCALAPPDATA%\MusicCut. Resume starts only missing files in their original positions. A server may restart a partial stream. Forget removes the local queue and incomplete cache, leaving saved audio and ZIPs intact. Existing 1.7 sessions have no recovery record.

Album names are displayed when available and used in tags, the {album} field and the suggested ZIP filename. Regular playlists retain their list title separately from track albums.

## Import from link
Paste a public YouTube or YouTube Music video, album or playlist. Choose Analyze, drag rows, then download authorized audio to the timeline, folder, ZIP or both folder and timeline. Public Spotify embeds provide metadata only. The app searches YouTube for similar titles, artists and durations. Automatic matching prefers Topic channels and checks version labels and duration. Click a failed Spotify row after the batch finishes to choose a specific YouTube video, then retry. Matches can differ and Spotify may expose only part of a list. No sign-in or protected streams.

Original copies compressed audio packets. FLAC and WAV cannot restore lost detail. Up to three transfers run together. Pause resumes partial transfers where supported. Retry keeps successes. Finish accepts a partial list. Ctrl+Z removes the group from the timeline while preserving source files in the selected library.

Naming fields are {num}, {title}, {artist}, {album}, {year}. Existing names get a numeric suffix. The updater verifies the SHA-256 digest from the official yt-dlp GitHub release.

For packaging, point MUSICCUT_DEPS to a folder containing the pinned yt-dlp.exe, yt-LICENSE.txt, node-LICENSE.txt and mutagen with its dist-info. MUSICCUT_NODE selects node.exe. Install Pillow in the build Python environment. These tools are bundled for end users.

![MusicCut timeline](preview.png)

A Windows audio editor for arranging, trimming and exporting a single timeline. Drop audio files or a ZIP, sort by track number and drag rows to rearrange playback. Original files stay intact.

## Appearance
Choose English or Ukrainian and a light or dark theme in the bottom bar. Changes are saved locally.

## Editing
- Scroll over Zoom, its slider or Fit to zoom around the visible playhead. Click Fit to show the mix. Scroll on the waveform to pan.
- Click or drag to seek. Drag the edges of a selected track to trim.
- Space and Play continue through subsequent tracks. Shift+Space previews just the selected track. Left and right seek 5 seconds, or 15 with Shift.
- Ctrl+Z undoes an edit. Ctrl+Y redoes it. Ctrl+Up and Ctrl+Down reorder tracks.
- Ctrl+S saves a project. Ctrl+Shift+O opens one. Projects reference local files, including extracted ZIP audio. Keep those files available.

## Export
MP3 stream copy preserves original compressed frames for compatible MP3 tracks. Cuts are frame-aligned and joins may have gaps. For sample-accurate trimming choose WAV. FLAC requires compatible integer sources up to 24 bits. Closing during export waits for the file to finish.

## Running from source
On Windows x64 install Python 3.12 with Tk, Pillow and mutagen. Set FFMPEG_HOME to the bin directory containing ffmpeg.exe, ffprobe.exe and ffplay.exe. Run python musiccut.py from the repository root. Run python -m unittest discover for tests.

## Building a portable EXE
Use a standard Windows Python installation with Pillow, a full Gyan FFmpeg essentials distribution with LICENSE and README.txt above bin, and .NET Framework 4.8. Run build.ps1 from the repository root in PowerShell. The launcher extracts the runtime to the current user's local application data. Review Python, Tcl/Tk and FFmpeg distribution licenses before redistributing a binary.
