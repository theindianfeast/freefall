using System;
using System.Diagnostics;
using System.IO;

namespace Freefall
{
    // No messages, paths, stack traces, task data or provider output on disk.
    internal static class Lifecycle
    {
        internal enum Event
        {
            Started, Exited, WindowClosed, MinimizedToTray, Restored, QuitRequested,
            DispatcherFailure, UnhandledFailure, MainFailure, BackendFailure, BackendExited,
            OverlayFailure, WatchdogTimeout, TaskStarted, TaskFinished, TaskFailed, TaskStopped
        }

        static readonly object Gate = new object();
        static readonly string Session = Guid.NewGuid().ToString("N").Substring(0, 8);
        internal static bool Enabled;
        static string FileName => Path.Combine(Profile.Root, "lifecycle.log");

        internal static void Record(Event kind, Exception error = null, int? code = null)
        {
            if (!Enabled) return;
            try
            {
                string line = DateTime.UtcNow.ToString("O") + " " + Session + " " + kind;
                if (error != null)
                {
                    line += " " + error.GetType().Name + " HRESULT=" + error.HResult.ToString("X8");
                    // Only a method name compiled into this executable, never arguments or source paths.
                    foreach (var frame in new StackTrace(error).GetFrames() ?? new StackFrame[0])
                    {
                        var method = frame.GetMethod();
                        if (method?.DeclaringType?.Assembly == typeof(Shell).Assembly)
                        {
                            line += " at " + method.DeclaringType.Name + "." + method.Name;
                            break;
                        }
                    }
                }
                if (code.HasValue) line += " exit=" + code.Value;
                lock (Gate)
                {
                    Directory.CreateDirectory(Profile.Root);
                    var file = new FileInfo(FileName);
                    if (file.Exists && file.Length > 65536)
                    {
                        File.Delete(FileName + ".old");
                        File.Move(FileName, FileName + ".old");
                    }
                    File.AppendAllText(FileName, line + Environment.NewLine);
                }
            }
            catch { /* Diagnostics must never prevent shutdown or recovery. */ }
        }

        internal static string Read()
        {
            lock (Gate)
            {
                string ReadOne(string path) => File.Exists(path) ? File.ReadAllText(path) : "";
                return ReadOne(FileName + ".old") + ReadOne(FileName);
            }
        }

        internal static void Clear()
        {
            lock (Gate)
            {
                File.Delete(FileName + ".old");
                File.Delete(FileName);
            }
        }
    }
}
