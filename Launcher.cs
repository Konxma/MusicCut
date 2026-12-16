using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("MusicCut")]
[assembly: AssemblyDescription("Local lossless audio editor")]
[assembly: AssemblyProduct("MusicCut")]
[assembly: AssemblyCompany("MusicCut")]
[assembly: AssemblyVersion("1.9.4.0")]
[assembly: AssemblyFileVersion("1.9.4.0")]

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
            foreach(string script in new[]{"test_engine.py","test_ui.py","test_zip_import.py","test_zip_ui.py","test_transport.py","test_links.py"})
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
            var launch=Python(installed,"musiccut.py",false);foreach(string arg in args)launch.Arguments+=" "+QuoteArg(arg);Process.Start(launch);return 0;
        }
        catch(Exception e)
        {
            if(verify){try{Directory.CreateDirectory(Root());File.WriteAllText(Path.Combine(Root(),"verify.txt"),e.ToString());}catch{}return 1;}
            MessageBox.Show("Could not start MusicCut.\n\n"+e.Message,"MusicCut",MessageBoxButtons.OK,MessageBoxIcon.Error);return 1;
        }
    }
}
