using System;
using System.IO;
using System.Text;
using System.Security.Cryptography;
using System.Web.Script.Serialization;
using Microsoft.Win32;

namespace Freefall
{
    public class Profile
    {
        internal static readonly string[] Vendors = { "fake", "openai", "anthropic", "gemini", "openrouter" };
        internal static readonly string[] Defaults = { "demo", "gpt-4.1", "claude-sonnet-4-5", "gemini-3.5-flash-lite", "openai/gpt-4.1" };
        internal static string Root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Freefall");
        static string FileName => Path.Combine(Root, "desktop.json");
        const string Startup = @"Software\Microsoft\Windows\CurrentVersion\Run";
        public int Vendor { get; set; }
        public string Model { get; set; } = "demo";
        public bool Microphone { get; set; }

        internal static Profile Load()
        {
            Directory.CreateDirectory(Root);
            if (!File.Exists(FileName)) return null;
            var value = new JavaScriptSerializer().Deserialize<Profile>(File.ReadAllText(FileName));
            if (value == null || value.Vendor < 0 || value.Vendor >= Vendors.Length)
                throw new InvalidDataException("Invalid profile");
            return value;
        }

        internal void Save()
        {
            var path = Path.Combine(Root, Path.GetRandomFileName());
            File.WriteAllText(path, new JavaScriptSerializer().Serialize(this));
            if (File.Exists(FileName)) File.Replace(path, FileName, null);
            else File.Move(path, FileName);
        }

        internal static void VerifyStorage()
        {
            // The installed smoke test must never read or change a user's real settings.
            var previous = Root;
            Root = Path.Combine(Path.GetTempPath(), Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(Root);
            try
            {
                var check = new Profile { Vendor = 1, Model = "example" };
                var sample = Guid.NewGuid().ToString("N");
                Lifecycle.Enabled = true;
                Lifecycle.Record(Lifecycle.Event.DispatcherFailure, new InvalidOperationException(sample));
                Lifecycle.Record(Lifecycle.Event.MinimizedToTray);
                var log = Lifecycle.Read();
                if (log.Contains(sample) || !log.Contains("DispatcherFailure") || !log.Contains("MinimizedToTray"))
                    throw new InvalidDataException("Unsafe or missing lifecycle diagnostics");
                Lifecycle.Clear();
                if (Lifecycle.Read().Length != 0) throw new InvalidDataException("Lifecycle log was not cleared");
                check.Store(sample);
                check.Save();
                var saved = Load();
                if (saved.Model != "example" || saved.ReadKey() != sample || File.ReadAllText(FileName).Contains(sample))
                    throw new InvalidDataException("Profile round trip failed");
            }
            finally
            {
                Lifecycle.Enabled = false;
                Directory.Delete(Root, true);
                Root = previous;
            }
        }

        internal static bool AtLogin()
        {
            using (var run = Registry.CurrentUser.OpenSubKey(Startup))
                return run?.GetValue("Freefall") != null;
        }

        internal static void Login(bool enabled)
        {
            using (var run = Registry.CurrentUser.CreateSubKey(Startup))
            {
                if (enabled) run.SetValue("Freefall", "\"" + typeof(Profile).Assembly.Location + "\"");
                else run.DeleteValue("Freefall", false);
            }
        }

        internal string KeyPath => Path.Combine(Root, Vendors[Vendor] + ".dpapi");
        byte[] Entropy => Encoding.UTF8.GetBytes("Freefall/" + Vendors[Vendor]);
        internal void Store(string key)
        {
            if (Vendor != 0 && key.Length > 0)
                File.WriteAllBytes(KeyPath, ProtectedData.Protect(Encoding.UTF8.GetBytes(key), Entropy, DataProtectionScope.CurrentUser));
        }

        internal string ReadKey()
        {
            if (Vendor == 0 || !File.Exists(KeyPath)) return "";
            return Encoding.UTF8.GetString(ProtectedData.Unprotect(File.ReadAllBytes(KeyPath), Entropy, DataProtectionScope.CurrentUser));
        }
    }
}
