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
        internal static readonly string[] Defaults = { "demo", "gpt-4.1", "claude-sonnet-4-5", "gemini-2.5-flash", "openai/gpt-4.1" };
        internal static readonly string Root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Freefall");
        static readonly string FileName = Path.Combine(Root, "desktop.json");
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
