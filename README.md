# MusicCut 1.5

![MusicCut timeline](preview.png)

A Windows audio editor for arranging, trimming and exporting a single timeline. Drop audio files or a ZIP, sort by track number and drag rows to rearrange playback. Original files stay intact.

## Editing
- Scroll over Zoom, its slider or Fit to zoom around the visible playhead. Click Fit to show the mix. Scroll on the waveform to pan.
- Click or drag to seek. Drag the edges of a selected track to trim.
- Space plays or stops. Left and right seek 5 seconds, or 15 with Shift.
- Ctrl+Z undoes an edit. Ctrl+Y redoes it. Ctrl+Up and Ctrl+Down reorder tracks.
- Ctrl+S saves a project. Ctrl+Shift+O opens one. Projects reference local files, including extracted ZIP audio. Keep those files available.

## Export
MP3 stream copy preserves original compressed frames for compatible MP3 tracks. Cuts are frame-aligned and joins may have gaps. For sample-accurate trimming choose WAV. FLAC requires compatible integer sources up to 24 bits. Closing during export waits for the file to finish.

## Running from source
On Windows x64 install Python 3.12 with Tk and set FFMPEG_HOME to the bin directory containing ffmpeg.exe, ffprobe.exe and ffplay.exe. Run python musiccut.py from the repository root. Run python -m unittest discover for tests.

## Building a portable EXE
Use a standard Windows Python installation with Pillow, a full Gyan FFmpeg essentials distribution with LICENSE and README.txt above bin, and .NET Framework 4.8. Run build.ps1 from the repository root in PowerShell. The launcher extracts the runtime to the current user's local application data. Review Python, Tcl/Tk and FFmpeg distribution licenses before redistributing a binary.
