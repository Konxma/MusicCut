using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("MusicCut")]
[assembly: AssemblyDescription("Local lossless audio editor")]
[assembly: AssemblyProduct("MusicCut")]
[assembly: AssemblyCompany("MusicCut")]
[assembly: AssemblyVersion("1.10.1.0")]
[assembly: AssemblyFileVersion("1.10.1.0")]

internal sealed class SetupView : Form
{
    private readonly Label detail;
    private readonly ProgressBar progress;
    private bool done;
    public SetupView()
    {
        Text="MusicCut"; StartPosition=FormStartPosition.CenterScreen; ClientSize=new Size(460,170);
        FormBorderStyle=FormBorderStyle.FixedDialog; MaximizeBox=false; MinimizeBox=false; BackColor=ColorTranslator.FromHtml("#131518");
        Font=new Font("Segoe UI",10f); ForeColor=ColorTranslator.FromHtml("#F3F5F7");
        try { Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
        var title=new Label { Text="Preparing MusicCut", Location=new Point(24,20), AutoSize=true, Font=new Font("Segoe UI Semibold",16f) };
        detail=new Label { Text="Extracting audio tools…", Location=new Point(24,62), Size=new Size(410,36), ForeColor=ColorTranslator.FromHtml("#B2BDC6") };
        progress=new ProgressBar { Location=new Point(24,109), Size=new Size(410,15), Style=ProgressBarStyle.Continuous, Minimum=0, Maximum=100 };
        Controls.Add(title); Controls.Add(detail); Controls.Add(progress);
        FormClosing += delegate(object sender, FormClosingEventArgs e) { if(!done)e.Cancel=true; };
    }
    public void Report(int percent,string text){ progress.Value=Math.Max(0,Math.Min(100,percent));detail.Text=text;Application.DoEvents(); }
    public void Finish(){done=true;Close();Dispose();}
}

internal static class Program
{
    private static string Root()
    {
        var chosen=Environment.GetEnvironmentVariable("MUSICCUT_CACHE_ROOT");
        return Path.GetFullPath(String.IsNullOrWhiteSpace(chosen) ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"MusicCut","Runtime") : chosen);
    }
    private static bool Ready(string dir)
    {
        return File.Exists(Path.Combine(dir,".complete")) && File.Exists(Path.Combine(dir,"app","musiccut.py")) &&
            File.Exists(Path.Combine(dir,"runtime","pythonw.exe")) && File.Exists(Path.Combine(dir,"app","bin","ffmpeg.exe")) &&
            File.Exists(Path.Combine(dir,"app","bin","ffprobe.exe")) && File.Exists(Path.Combine(dir,"app","bin","ffplay.exe"));
    }
    private static Version RuntimeVersion(string name)
    {
        Match match=Regex.Match(name,@"\A([0-9]+\.[0-9]+\.[0-9]+)-[a-f0-9]{16}\z");
        Version version;
        return match.Success && Version.TryParse(match.Groups[1].Value,out version) ? version : null;
    }
    private static bool IsLink(string path)
    {
        return (File.GetAttributes(path) & FileAttributes.ReparsePoint)!=0;
    }
    // A pre-1.9.6 runtime has a completion marker but no inventory. In that
    // case only remove files also present in this build, plus Python bytecode.
    private static HashSet<string> PayloadFiles()
    {
        var names=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("MusicCut.Payload"))
        using(var zip=new ZipArchive(stream,ZipArchiveMode.Read))
            foreach(var entry in zip.Entries)names.Add(entry.FullName);
        return names;
    }
    private static bool OnlyRuntimeFiles(string dir,string prefix,HashSet<string> names)
    {
        foreach(string entry in Directory.EnumerateFileSystemEntries(dir))
        {
            FileAttributes attr=File.GetAttributes(entry);
            if((attr & FileAttributes.ReparsePoint)!=0)return false;
            string rel=prefix+Path.GetFileName(entry);
            if((attr & FileAttributes.Directory)!=0)
            {
                if(prefix=="" && rel!="app" && rel!="runtime")return false;
                if(!OnlyRuntimeFiles(entry,rel+"/",names))return false;
                continue;
            }
            if(rel==".complete" || rel==".files")continue;
            if(prefix=="")return false;
            if(!names.Contains(rel) && !(rel.Contains("/__pycache__/") && rel.EndsWith(".pyc",StringComparison.OrdinalIgnoreCase)))return false;
            // Windows denies write access to loaded executables, including
            // older editors that do not yet have an explicit runtime lock.
            if(rel.EndsWith(".exe",StringComparison.OrdinalIgnoreCase))
                using(File.Open(entry,FileMode.Open,FileAccess.ReadWrite,FileShare.None)){}
        }
        return true;
    }
    private static void CleanOldVersions(string root)
    {
        root=Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar);
        Version current=RuntimeVersion(PayloadVersion.Id);
        string active=Path.Combine(root,PayloadVersion.Id);
        if(current==null || IsLink(root) || !Ready(active) || IsLink(active) ||
           File.ReadAllText(Path.Combine(active,".complete"))!=PayloadVersion.Id)return;
        HashSet<string> legacy=null;
        foreach(string item in Directory.GetDirectories(root))
        {
            string path=Path.GetFullPath(item);
            string id=Path.GetFileName(path);
            Version version=RuntimeVersion(id);
            if(version==null || version>=current ||
               !String.Equals(Path.GetDirectoryName(path),root,StringComparison.OrdinalIgnoreCase))continue;
            try
            {
                if(IsLink(path) || !Ready(path))continue;
                string marker=Path.Combine(path,".complete"),manifest=Path.Combine(path,".files");
                if(IsLink(marker) || new FileInfo(marker).Length>100 || File.ReadAllText(marker)!=id)continue;
                using(File.Open(marker,FileMode.Open,FileAccess.Read,FileShare.None)){}
                HashSet<string> files;
                if(File.Exists(manifest))
                {
                    if(IsLink(manifest) || new FileInfo(manifest).Length>1024*1024)continue;
                    files=new HashSet<string>(File.ReadAllLines(manifest),StringComparer.OrdinalIgnoreCase);
                }
                else files=legacy ?? (legacy=PayloadFiles());
                if(!OnlyRuntimeFiles(path,"",files))continue;
                // Rename first. A busy folder stays intact, and an old launcher
                // can never start a half-removed copy at the original path.
                string retired=Path.Combine(root,".retired-"+Guid.NewGuid().ToString("N"));
                Directory.Move(path,retired);
                Directory.Delete(retired,true);
            }
            catch(IOException){} // Locked or concurrently removed. Retry on next launch.
            catch(UnauthorizedAccessException){}
        }
    }
    private static void AfterLaunch(Process editor,string root)
    {
        // Never prune on verification, failed first launch, or an overridden cache path.
        if(editor==null || !String.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("MUSICCUT_CACHE_ROOT")))return;
        try
        {
            if(Directory.GetDirectories(root).Length<2)return;
            for(int i=0;i<100 && !editor.WaitForExit(100);i++)
            {
                editor.Refresh();
                if(editor.MainWindowHandle==IntPtr.Zero || !editor.MainWindowTitle.StartsWith("MusicCut ",StringComparison.Ordinal))continue;
                CleanOldVersions(root);
                return;
            }
        }
        catch(Exception){} // Maintenance must never prevent the editor from opening.
    }
    private static string Extract(string root,bool quiet)
    {
        Directory.CreateDirectory(root); string dest=Path.Combine(root,PayloadVersion.Id);
        if(Ready(dest))return dest;
        using(var mutex=new Mutex(false,"Local\\MusicCut-Setup-"+PayloadVersion.Id))
        {
            bool owns=false; SetupView view=null; string stage=null;
            try
            {
                try { owns=mutex.WaitOne(TimeSpan.FromMinutes(10)); } catch(AbandonedMutexException){owns=true;}
                if(!owns)throw new TimeoutException("A previous launch is still preparing MusicCut.");
                if(Ready(dest))return dest;
                if(!quiet){view=new SetupView();view.Show();view.Report(0,"Extracting audio tools…");}
                stage=Path.Combine(root,".staging-"+Guid.NewGuid().ToString("N"));Directory.CreateDirectory(stage);
                string prefix=Path.GetFullPath(stage)+Path.DirectorySeparatorChar;
                using(Stream resource=Assembly.GetExecutingAssembly().GetManifestResourceStream("MusicCut.Payload"))
                {
                    if(resource==null)throw new InvalidDataException("Missing embedded package.");
                    using(var zip=new ZipArchive(resource,ZipArchiveMode.Read,false))
                    {
                        long total=0,done=0;foreach(var entry in zip.Entries)total+=entry.Length;
                        int previous=-1;byte[] buffer=new byte[1024*1024];
                        foreach(var entry in zip.Entries)
                        {
                            var file=Path.GetFullPath(Path.Combine(stage,entry.FullName.Replace('/',Path.DirectorySeparatorChar)));
                            if(!file.StartsWith(prefix,StringComparison.OrdinalIgnoreCase))throw new InvalidDataException("Invalid path in package.");
                            if(entry.Name.Length==0){Directory.CreateDirectory(file);continue;}
                            Directory.CreateDirectory(Path.GetDirectoryName(file));
                            using(var input=entry.Open())using(var output=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                            {
                                int n;while((n=input.Read(buffer,0,buffer.Length))>0)
                                {
                                    output.Write(buffer,0,n);done+=n;
                                    int percent=total>0?(int)(100L*done/total):100;
                                    if(view!=null && percent!=previous){view.Report(percent,"Preparing components: "+percent+"%");previous=percent;}
                                }
                            }
                        }
                    }
                }
                File.WriteAllLines(Path.Combine(stage,".files"),PayloadFiles());
                File.WriteAllText(Path.Combine(stage,".complete"),PayloadVersion.Id);
                if(Directory.Exists(dest))Directory.Move(dest,dest+".incomplete-"+DateTime.UtcNow.Ticks);
                Directory.Move(stage,dest);stage=null;
                if(!Ready(dest))throw new IOException("Could not verify extracted files.");
                return dest;
            }
            finally
            {
                // Only the newly created, uniquely named staging directory belongs to this operation.
                if(stage!=null && Directory.Exists(stage)){try{Directory.Delete(stage,true);}catch{}}
                if(view!=null)view.Finish();if(owns)mutex.ReleaseMutex();
            }
        }
    }
    private static ProcessStartInfo Python(string installed,string script,bool console)
    {
        var runtime=Path.Combine(installed,"runtime");var app=Path.Combine(installed,"app");
        var psi=new ProcessStartInfo(Path.Combine(runtime,console?"python.exe":"pythonw.exe"),"-s \""+Path.Combine(app,script)+"\"");
        psi.WorkingDirectory=app;psi.UseShellExecute=false;psi.CreateNoWindow=true;
        psi.EnvironmentVariables.Remove("PYTHONPATH");psi.EnvironmentVariables["PYTHONHOME"]=runtime;psi.EnvironmentVariables["PYTHONNOUSERSITE"]="1";
        psi.EnvironmentVariables["PYTHONUTF8"]="1";psi.EnvironmentVariables["TCL_LIBRARY"]=Path.Combine(runtime,"tcl","tcl8.6");psi.EnvironmentVariables["TK_LIBRARY"]=Path.Combine(runtime,"tcl","tk8.6");
        psi.EnvironmentVariables["FFMPEG_HOME"]=Path.Combine(app,"bin");
        return psi;
    }
    private static string QuoteArg(string arg)
    {
        // Standard Windows argv quoting, including embedded quotes and trailing backslashes.
        var result=new StringBuilder("\"");int slashes=0;
        foreach(char c in arg){if(c=='\\'){slashes++;continue;}if(c=='\"'){result.Append('\\',slashes*2+1);result.Append(c);}else{result.Append('\\',slashes);result.Append(c);}slashes=0;}
        result.Append('\\',slashes*2);result.Append('"');return result.ToString();
    }
    private static int Verify(string installed,string root)
    {
        string log=Path.Combine(root,"verify.txt");int result=0;
        using(var writer=new StreamWriter(log,false,System.Text.Encoding.UTF8))
        {
            writer.WriteLine("MusicCut bundled runtime: "+installed);
            foreach(string script in new[]{"test_engine.py","test_ui.py","test_zip_import.py","test_zip_ui.py","test_transport.py","test_links.py","test_player.py","test_player_files.py"})
            {
                var psi=Python(installed,script,true);psi.RedirectStandardOutput=true;psi.RedirectStandardError=true;
                using(var p=Process.Start(psi)){string stdout=p.StandardOutput.ReadToEnd();string stderr=p.StandardError.ReadToEnd();p.WaitForExit();writer.WriteLine(script+": "+p.ExitCode);writer.WriteLine(stdout);writer.WriteLine(stderr);if(p.ExitCode!=0)result=1;}
            }
        }
        return result;
    }
    [STAThread]
    public static int Main(string[] args)
    {
        Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
        bool verify=Array.IndexOf(args,"--verify")>=0;
        try
        {
            string root=Root();string installed=Extract(root,verify);
            if(verify)return Verify(installed,root);
            var launch=Python(installed,"musiccut.py",false);foreach(string arg in args)launch.Arguments+=" "+QuoteArg(arg);
            using(Process editor=Process.Start(launch)){AfterLaunch(editor,root);}
            return 0;
        }
        catch(Exception e)
        {
            if(verify){try{Directory.CreateDirectory(Root());File.WriteAllText(Path.Combine(Root(),"verify.txt"),e.ToString());}catch{}return 1;}
            MessageBox.Show("Could not start MusicCut.\n\n"+e.Message,"MusicCut",MessageBoxButtons.OK,MessageBoxIcon.Error);return 1;
        }
    }
}
