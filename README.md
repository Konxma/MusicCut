# MusicCut 1.9.5

Timeline preview uses one Windows audio device with an adjustable crossfade (default 8 ms, range 0–500 ms, capped at half of each adjacent clip) at joins. Select Transition next to Fit before starting playback. Zero disables overlap. Preview is 48 kHz stereo. Exports and source files retain their existing timing and formats.

## Save location
Use Save location on the main window or in the link dialog to select the MusicCut library. The default is Music/MusicCut. New albums go to Downloads under a readable album name. ZIP files go to Downloads too. Enable Ask each time to select another location for individual jobs. The export and project dialogs start in Exports and Projects. ImportedAudio holds extracted ZIP sources needed by projects. Existing files and queues retain their paths. Internal settings, history records and partial downloads stay in the local application data directory.

## Download history
Click History on the main window or choose Download history in Import from link. Search by artist, album or track and filter by status. Select tracks with Ctrl or Shift, then add them to the timeline or copy them into the current library. Double-click a track for details. Closing or canceling a download keeps completed tracks and recoverable partial transfers under %LOCALAPPDATA%\MusicCut. Resume starts only missing files in their original positions. A server may restart a partial stream. Forget removes the local queue and incomplete cache, leaving saved audio and ZIPs intact. Existing 1.7 sessions have no recovery record.

Album names are displayed when available and used in tags, the {album} field and the suggested ZIP filename. Regular playlists retain their list title separately from track albums.

## Import from link
Paste a public YouTube or YouTube Music video, album or playlist. Choose Analyze, drag rows, then download authorized audio to the timeline, folder, ZIP or both folder and timeline. Public Spotify embeds provide metadata only. The app searches YouTube for similar titles, artists and durations. Automatic matching prefers Topic channels and checks version labels and duration. Click a failed Spotify row after the batch finishes to choose a specific YouTube video, then retry. Matches can differ and Spotify may expose only part of a list. No sign-in or protected streams.

Original copies compressed audio packets. FLAC and WAV cannot restore lost detail. Up to three transfers run together. Pause resumes partial transfers where supported. Retry keeps successes. Finish accepts a partial list. Ctrl+Z removes the group from the timeline while preserving source files. Timeline sources are retained under %LOCALAPPDATA%\MusicCut\Downloads for saved projects.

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
On Windows x64 install Python 3.12 with Tk and set FFMPEG_HOME to the bin directory containing ffmpeg.exe, ffprobe.exe and ffplay.exe. Run python musiccut.py from the repository root. Run python -m unittest discover for tests.

## Building a portable EXE
Use a standard Windows Python installation with Pillow, a full Gyan FFmpeg essentials distribution with LICENSE and README.txt above bin, and .NET Framework 4.8. Run build.ps1 from the repository root in PowerShell. The launcher extracts the runtime to the current user's local application data. Review Python, Tcl/Tk and FFmpeg distribution licenses before redistributing a binary.
