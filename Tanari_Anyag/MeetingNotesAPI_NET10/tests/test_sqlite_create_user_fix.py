from pathlib import Path
import unittest

BASE = Path(__file__).resolve().parents[1] / "MeetingNotesAPI"

class TestCreateUserFix(unittest.TestCase):
    def test_source_creation_isolated_build(self):
        ps = (BASE / "scripts/09_UJ_FELHASZNALO.ps1").read_text(encoding="utf-8-sig")
        self.assertNotIn("dotnet run", ps)
        for needle in ["dotnet publish", "-p:UseAppHost=false", "-p:BaseOutputPath=", "-p:BaseIntermediateOutputPath=", "-p:MSBuildProjectExtensionsPath=", "Push-Location $ApiDirectory", "Remove-Item Env:MEETINGNOTES_NEW_USER_PASSWORD"]:
            self.assertIn(needle, ps)
        self.assertIn("& dotnet $cliDll --create-user", ps)
    def test_vulnerable_dependency_not_pinned(self):
        csproj=(BASE / "MeetingNotesAPI.csproj").read_text(encoding="utf-8")
        self.assertIn('SQLitePCLRaw.bundle_e_sqlite3" Version="2.1.14', csproj)
        self.assertIn('Microsoft.EntityFrameworkCore.Sqlite" Version="10.0.14', csproj)
        self.assertIn('Microsoft.AspNetCore.Identity.EntityFrameworkCore" Version="10.0.14', csproj)
    def test_db_path_visible_to_operator(self):
        code=(BASE / "Program.cs").read_text(encoding="utf-8")
        self.assertIn('[SQLite] Adatbazis: {sqliteFile}',code)
        self.assertIn('EnsureCreatedAsync()', code)

if __name__ == '__main__':
    unittest.main()
