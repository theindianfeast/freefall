using System;
using System.Diagnostics;
using System.IO;
using System.Speech.Recognition;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Threading;
using Forms = System.Windows.Forms;

namespace Freefall
{
    public partial class Shell : Window
    {
        readonly Forms.NotifyIcon tray = new Forms.NotifyIcon();
        readonly string[] modes = { "dry-run", "guide", "background", "drive" };
        readonly bool smoke;
        Profile profile = new Profile();
        Process worker;
        SpeechRecognitionEngine speech;
        bool recording, stopping, closing, replied, failed;
        string draft;
        readonly System.Collections.Generic.List<Window> markers = new System.Collections.Generic.List<Window>();
        readonly DispatcherTimer markerTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(15) };
        bool trayNotice;

        [STAThread]
        public static int Main(string[] args)
        {
            bool test = args.Length == 1 && args[0] == "--smoke";
            Lifecycle.Enabled = !test;
            Lifecycle.Record(Lifecycle.Event.Started);
            AppDomain.CurrentDomain.UnhandledException += (_, e) =>
                Lifecycle.Record(Lifecycle.Event.UnhandledFailure, e.ExceptionObject as Exception);
            try
            {
                var app = new Application();
                // Record fatal exceptions without letting a damaged process continue to drive input.
                app.DispatcherUnhandledException += (_, e) => Lifecycle.Record(Lifecycle.Event.DispatcherFailure, e.Exception);
                int exit = app.Run(new Shell(test));
                Lifecycle.Record(Lifecycle.Event.Exited, code: exit);
                return exit;
            }
            catch (Exception error)
            {
                Lifecycle.Record(Lifecycle.Event.MainFailure, error);
                if (!test) MessageBox.Show("Freefall stopped unexpectedly. Check Settings > Diagnostics after restarting.", "Freefall");
                return 1;
            }
        }

        Shell(bool test)
        {
            InitializeComponent();
            smoke = test;
            Vendor.ItemsSource = Profile.Vendors;
            Vendor.SelectionChanged += (_, __) => {
                Key.Clear();
                GeminiHint.Visibility = Vendor.SelectedItem as string == "gemini" ? Visibility.Visible : Visibility.Collapsed;
                if (Vendor.SelectedIndex >= 0) Model.Text = Profile.Defaults[Vendor.SelectedIndex];
            };
            Mode.SelectionChanged += (_, __) => Describe();
            Target.TextChanged += (_, __) => Describe();
            Loaded += Ready;
            markerTimer.Tick += ClearMarkers;
            StateChanged += (_, __) => {
                if (WindowState == WindowState.Minimized && tray.Visible)
                {
                    StopMic();
                    Hide();
                    Lifecycle.Record(Lifecycle.Event.MinimizedToTray);
                    if (!trayNotice)
                    {
                        trayNotice = true;
                        try { tray.ShowBalloonTip(4000, "Freefall is still running", "Double-click the tray icon to restore the window.", Forms.ToolTipIcon.Info); }
                        catch (System.ComponentModel.Win32Exception) { Restore(); }
                    }
                }
            };
            Talk.LostMouseCapture += (_, __) => StopMic();
            Deactivated += (_, __) => StopMic();
            Closing += (_, e) => {
                StopMic();
                if (worker != null) { e.Cancel = true; closing = true; Cancel(null, null); }
            };
            Closed += (_, __) => { Lifecycle.Record(Lifecycle.Event.WindowClosed); ClearMarkers(null, null); speech?.Dispose(); tray.Dispose(); };
        }

        void Ready(object sender, RoutedEventArgs args)
        {
            if (smoke)
            {
                Profile.VerifyStorage();
                Receive("{\"kind\":\"error\",\"value\":\"Quota reached\"}");
                Receive("{\"kind\":\"client_error\",\"value\":\"Client stopped\"}");
                if (Status.Text != "Quota reached") throw new InvalidDataException("Lost provider failure");
                Mode.SelectedIndex = 1;
                Receive("{\"kind\":\"point\",\"value\":[120,120]}");
                Receive("{\"kind\":\"point\",\"value\":[240,240]}");
                if (markers.Count != 2 || !markerTimer.IsEnabled || markerTimer.Interval.TotalSeconds < 15)
                    throw new InvalidDataException("Guide markers not retained");
                ClearMarkers(null, null);
                Mode.SelectedIndex = 0;
                TaskText.Text = "demo";
                Begin(null, null);
                return;
            }
            tray.Icon = System.Drawing.SystemIcons.Application;
            tray.Text = "Freefall";
            tray.DoubleClick += (_, __) => Restore();
            var menu = new Forms.ContextMenuStrip();
            menu.Items.Add("Open Freefall", null, (_, __) => Restore());
            menu.Items.Add("Stop task", null, (_, __) => Cancel(null, null));
            menu.Items.Add("Quit", null, (_, __) => { Lifecycle.Record(Lifecycle.Event.QuitRequested); Close(); });
            tray.ContextMenuStrip = menu;
            tray.Visible = true;
            try
            {
                var saved = Profile.Load();
                if (saved == null)
                {
                    if (MessageBox.Show(this, "Start with a local dry run. Nothing is shared until you start a task.\n\nCloud models receive the task and screenshots. Use a private app to limit capture. Close sensitive content first. Microphone access is off by default.\n\nContinue?", "Welcome to Freefall", MessageBoxButton.OKCancel) != MessageBoxResult.OK)
                    { Close(); return; }
                    profile.Save();
                }
                else profile = saved;
                Auto.IsChecked = Profile.AtLogin();
            }
            catch { Status.Text = "Could not read settings. Check folder permissions and save again."; }
            Vendor.SelectedIndex = profile.Vendor;
            Model.Text = profile.Model;
            Microphone.IsChecked = profile.Microphone;
            Talk.IsEnabled = profile.Microphone;
            Answer.Text = "Try a local demo by typing a task. For a live model, choose a provider in Settings.";
            Describe();
        }

        void Restore() { Show(); WindowState = WindowState.Normal; Activate(); Lifecycle.Record(Lifecycle.Event.Restored); }

        void Describe()
        {
            string scope = Target.Text.Trim().Length == 0 ? "Entire primary display" : "Only " + Target.Text.Trim();
            Scope.Text = scope + "  →  " + (profile.Vendor == 0 ? "Local demo" : Profile.Vendors[profile.Vendor] + " / " + profile.Model)
                + (Mode.SelectedIndex < 2 ? "  ·  No input sent" : "  ·  Can change the target app");
        }

        void Save(object sender, RoutedEventArgs args)
        {
            try
            {
                var next = new Profile { Vendor = Vendor.SelectedIndex, Model = Model.Text.Trim(), Microphone = Microphone.IsChecked == true };
                if (next.Vendor == 0) next.Model = Model.Text = "demo";
                if (next.Model.Length == 0) { Status.Text = "Enter a model ID."; return; }
                next.Store(Key.Password.Trim());
                Key.Clear();
                Profile.Login(Auto.IsChecked == true);
                next.Save();
                profile = next;
                Talk.IsEnabled = profile.Microphone;
                Describe();
                Status.Text = "Settings saved.";
            }
            catch { Status.Text = "Could not save settings. Check Windows account and folder permissions."; }
        }

        void RemoveKey(object sender, RoutedEventArgs args)
        {
            try {
                File.Delete(new Profile { Vendor = Vendor.SelectedIndex }.KeyPath);
                Key.Clear();
                Status.Text = "Key removed.";
            } catch { Status.Text = "Key could not be removed."; }
        }

        void Listen(object sender, MouseButtonEventArgs args)
        {
            if (!profile.Microphone || worker != null || speech != null) return;
            args.Handled = true;
            try
            {
                speech = new SpeechRecognitionEngine();
                speech.LoadGrammar(new DictationGrammar());
                speech.SetInputToDefaultAudioDevice();
                speech.SpeechRecognized += (_, ev) => Dispatcher.InvokeAsync(() => {
                    if (!closing) TaskText.AppendText(ev.Result.Text + " ");
                });
                speech.RecognizeCompleted += (_, __) => Dispatcher.InvokeAsync(() => {
                    EndMic();
                    Status.Text = "Review your transcript before starting.";
                });
                recording = true;
                Talk.CaptureMouse();
                Start.IsEnabled = Settings.IsEnabled = false;
                Activity.Text = "●  Microphone on";
                speech.RecognizeAsync(RecognizeMode.Multiple);
            }
            catch { EndMic(); Status.Text = "Check microphone access and install a Windows speech language."; }
        }

        void ReleaseMic(object sender, MouseButtonEventArgs args) { StopMic(); }
        void StopMic()
        {
            if (!recording) return;
            recording = false;
            Talk.ReleaseMouseCapture();
            try { speech.RecognizeAsyncStop(); } catch { EndMic(); }
        }
        void EndMic()
        {
            recording = false;
            Talk.ReleaseMouseCapture();
            speech?.Dispose();
            speech = null;
            Start.IsEnabled = Settings.IsEnabled = true;
            Activity.Text = "●  Idle";
        }

        void Reset(object sender, RoutedEventArgs args) { TaskText.Clear(); Answer.Clear(); }
        void Forget(object sender, RoutedEventArgs args) { History.Clear(); Answer.Clear(); }

        string failureDetail;

        static ProcessStartInfo Broker(string option)
        {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            return new ProcessStartInfo(Path.Combine(root, @"brain\python\python.exe"), "-I -B -m freefall.desktop" + option) {
                WorkingDirectory = root, CreateNoWindow = true, UseShellExecute = false,
                RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true
            };
        }

        void ShowLifecycle(object sender, RoutedEventArgs args)
        {
            try { CrashLog.Text = Lifecycle.Read(); CrashLog.ScrollToEnd(); }
            catch { Status.Text = "Could not read the lifecycle log."; }
        }

        void ClearDiagnostics(object sender, RoutedEventArgs args)
        {
            Diagnostics.Clear();
            CrashLog.Clear();
            try { Lifecycle.Clear(); }
            catch { Status.Text = "Could not clear the lifecycle log."; }
        }

        // Only fixed outcomes from the broker. Never record task data, model text or stderr.
        void Log(int vendor, string operation, string outcome)
        {
            var line = DateTime.Now.ToString("HH:mm:ss") + "  " + Profile.Vendors[vendor] + "  " + operation + "  " + outcome;
            Diagnostics.Text = line + Environment.NewLine + Diagnostics.Text;
            if (Diagnostics.Text.Length > 16000) Diagnostics.Text = Diagnostics.Text.Substring(0, 16000);
        }

        async void TestConnection(object sender, RoutedEventArgs args)
        {
            if (worker != null || speech != null) return;
            int index = Vendor.SelectedIndex;
            if (index <= 0) { Status.Text = "Local demo needs no connection."; return; }
            string vendor = Profile.Vendors[index], model = Model.Text.Trim();
            if (model.Length == 0) { Status.Text = "Enter a model ID."; return; }
            if (MessageBox.Show(this, "Send a generated white square and a short test prompt to " + vendor +
                "? This may use quota. No screen, microphone or task data is sent.", "Test connection",
                MessageBoxButton.YesNo, MessageBoxImage.Question, MessageBoxResult.No) != MessageBoxResult.Yes) return;
            try
            {
                string key = Key.Password.Trim();
                if (key.Length == 0) key = new Profile { Vendor = index }.ReadKey();
                if (key.Length == 0) { Status.Text = "Enter an API key first."; return; }
                var json = new JavaScriptSerializer().Serialize(new { vendor, model, key });
                Settings.IsEnabled = Start.IsEnabled = Talk.IsEnabled = false;
                Status.Text = "Testing connection…";
                stopping = false;
                worker = Process.Start(Broker(" --test-connection"));
                var current = worker;
                current.BeginErrorReadLine();
                byte[] bytes = Encoding.UTF8.GetBytes(json + "\n");
                await current.StandardInput.BaseStream.WriteAsync(bytes, 0, bytes.Length);
                current.StandardInput.Close();
                var output = current.StandardOutput.ReadToEndAsync();
                if (!await System.Threading.Tasks.Task.Run(() => current.WaitForExit(40000)))
                {
                    current.Kill();
                    Status.Text = "Connection test timed out.";
                    return;
                }
                var result = new JavaScriptSerializer().Deserialize<System.Collections.Generic.Dictionary<string, string>>(await output);
                Status.Text = result != null && (result["kind"] == "error" || (current.ExitCode == 0 && result["kind"] == "status"))
                    ? result["value"] : "Connection test failed. Check the installation.";
            }
            catch { Status.Text = "Could not test connection. Check the saved key and installation."; }
            finally
            {
                Log(index, "Connection", Status.Text);
                worker?.Dispose();
                worker = null;
                Settings.IsEnabled = Start.IsEnabled = true;
                Talk.IsEnabled = profile.Microphone;
                if (closing) Close();
            }
        }

        async void Begin(object sender, RoutedEventArgs args)
        {
            if (worker != null || speech != null) return;
            ClearMarkers(null, null);
            draft = TaskText.Text.Trim();
            var mode = modes[Mode.SelectedIndex];
            var app = Target.Text.Trim();
            if (draft.Length == 0) { Status.Text = "Describe a task first."; return; }
            if (Mode.SelectedIndex >= 2 && app.Length == 0) { Status.Text = "Actions require a private app."; return; }
            if (profile.Vendor == 0 && mode != "dry-run") { Status.Text = "Demo is dry run only. Select a provider in Settings."; return; }
            if (profile.Vendor != 0 && MessageBox.Show(this, Scope.Text + "\n\nShare the task and screenshots with this provider? Hide private information before continuing.", "Start " + mode, MessageBoxButton.YesNo, MessageBoxImage.Warning, MessageBoxResult.No) != MessageBoxResult.Yes) return;
            DispatcherTimer watchdog = null;
            try
            {
                var key = profile.ReadKey();
                if (profile.Vendor != 0 && key.Length == 0) { Status.Text = "Save an API key in Settings."; return; }
                var json = new JavaScriptSerializer().Serialize(new { vendor = Profile.Vendors[profile.Vendor], model = profile.Model, mode, app, text = draft, key });
                var info = Broker(smoke ? " --smoke" : "");
                failureDetail = null;
                stopping = replied = failed = false;
                Options.IsEnabled = Clear.IsEnabled = Start.IsEnabled = Settings.IsEnabled = Talk.IsEnabled = false;
                Stop.IsEnabled = true;
                Answer.Clear();
                Key.Clear();
                Status.Text = "Connecting…";
                Activity.Text = smoke ? "Simulated capture" : "●  Capture · " + mode;
                tray.Text = "Freefall • " + Activity.Text;
                Lifecycle.Record(Lifecycle.Event.TaskStarted);
                worker = Process.Start(info);
                var current = worker;
                watchdog = new DispatcherTimer { Interval = TimeSpan.FromSeconds(225) };
                watchdog.Tick += (_, __) => {
                    watchdog.Stop();
                    if (worker == current && !current.HasExited)
                    {
                        Lifecycle.Record(Lifecycle.Event.WatchdogTimeout);
                        // Only terminate the broker. Its pipe closes and Rust releases held input.
                        try { current.Kill(); } catch (InvalidOperationException) { }
                        Status.Text = "Backend timed out.";
                    }
                };
                watchdog.Start();
                worker.BeginErrorReadLine();
                byte[] bytes = Encoding.UTF8.GetBytes(json + "\n");
                await worker.StandardInput.BaseStream.WriteAsync(bytes, 0, bytes.Length);
                await worker.StandardInput.BaseStream.FlushAsync();
                string line;
                while ((line = await worker.StandardOutput.ReadLineAsync()) != null) Receive(line);
                await System.Threading.Tasks.Task.Run(() => worker.WaitForExit());
                watchdog.Stop();
                Lifecycle.Record(Lifecycle.Event.BackendExited, code: worker.ExitCode);
                failed |= worker.ExitCode != 0;
                Status.Text = stopping ? "Cancelled" : failed ? "Task failed. " + (failureDetail ?? Status.Text) : "Finished";
            }
            catch (Exception error)
            {
                Lifecycle.Record(Lifecycle.Event.BackendFailure, error);
                failed = true;
                Cancel(null, null);
                Status.Text = "Freefall lost its backend. Check Settings > Diagnostics.";
            }
            finally
            {
                worker?.Dispose();
                worker = null;
                watchdog?.Stop();
                Lifecycle.Record(failed ? Lifecycle.Event.TaskFailed : stopping ? Lifecycle.Event.TaskStopped : Lifecycle.Event.TaskFinished);
                Log(profile.Vendor, "Task", stopping ? "Cancelled" : failed ? failureDetail ?? "Client failed" : "Finished");
                History.Text = DateTime.Now.ToShortTimeString() + "   " + mode + "   ·   " + Status.Text + "\n" + draft + "\n" + Answer.Text + "\n\n" + History.Text;
                Options.IsEnabled = Clear.IsEnabled = Start.IsEnabled = Settings.IsEnabled = true;
                Talk.IsEnabled = profile.Microphone;
                Stop.IsEnabled = false;
                Activity.Text = "●  Idle";
                tray.Text = "Freefall";
                if (smoke) Application.Current.Shutdown(!failed && replied ? 0 : 1);
                else if (closing) Close();
            }
        }

        void Cancel(object sender, RoutedEventArgs args)
        {
            StopMic();
            if (worker == null || stopping) return;
            stopping = true;
            Status.Text = "Stopping and releasing input…";
            try { worker.StandardInput.Close(); }
            catch (IOException) { }
            catch (InvalidOperationException) { }
        }

        void Receive(string line)
        {
            var data = new JavaScriptSerializer().Deserialize<System.Collections.Generic.Dictionary<string, object>>(line);
            var value = data["value"];
            switch ((string)data["kind"])
            {
                case "stopped": stopping = true; break;
                case "reply": replied = true; Answer.AppendText(value + "\n"); break;
                case "detail": Answer.AppendText(value + "\n"); break;
                case "status": if (!stopping && !failed) Status.Text = value.ToString(); break;
                case "client_error":
                    if (!failed) failureDetail = Status.Text = value.ToString();
                    failed = true;
                    break;
                case "error":
                    failed = true;
                    if (failureDetail == null) failureDetail = value.ToString();
                    Status.Text = failureDetail;
                    break;
                case "point":
                    if (!stopping && !closing && Mode.SelectedIndex == 1 && value is System.Collections.IList xy && xy.Count == 2)
                    {
                        try { Mark(Convert.ToDouble(xy[0]), Convert.ToDouble(xy[1])); }
                        catch (Exception error) { Lifecycle.Record(Lifecycle.Event.OverlayFailure, error); }
                    }
                    break;
            }
        }

        void ClearMarkers(object sender, EventArgs args)
        {
            markerTimer.Stop();
            foreach (var ring in markers) ring.Close();
            markers.Clear();
        }

        void Mark(double x, double y)
        {
            var target = PresentationSource.FromVisual(this)?.CompositionTarget;
            if (target == null || double.IsNaN(x) || double.IsNaN(y) || double.IsInfinity(x) || double.IsInfinity(y)) return;
            var scale = target.TransformFromDevice;
            var p = scale.Transform(new Point(x, y));
            var ring = new Window {
                Width = 58, Height = 58, Left = p.X - 29, Top = p.Y - 29,
                WindowStyle = WindowStyle.None, AllowsTransparency = true, Background = Brushes.Transparent,
                IsHitTestVisible = false, ShowInTaskbar = false, ShowActivated = false, Topmost = true,
                Content = new System.Windows.Shapes.Ellipse { Stroke = Brushes.DeepSkyBlue, StrokeThickness = 5 }
            };
            if (markers.Count == 6)
            {
                markers[0].Close();
                markers.RemoveAt(0);
            }
            ring.Show();
            markers.Add(ring);
            markerTimer.Stop();
            markerTimer.Start();
        }
    }
}
