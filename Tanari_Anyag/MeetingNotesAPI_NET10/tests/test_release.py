"""Forrásszintű release smoke teszt; nem helyettesíti a .NET / SQL / SMTP integrációt."""
from pathlib import Path
import json
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "MeetingNotesWeb"
API = ROOT / "MeetingNotesAPI"

class TestRelease(unittest.TestCase):
    def test_three_tier_separation(self):
        self.assertTrue((WEB / "index.html").exists())
        self.assertTrue((WEB / "css/site.css").exists())
        self.assertTrue((WEB / "js/app.js").exists())
        self.assertFalse((API / "wwwroot/app").exists())
        self.assertNotIn("UseStaticFiles", (API / "Program.cs").read_text())

    def test_auth_pages(self):
        h = (WEB / "index.html").read_text()
        for key in ["loginForm", "registerForm", "forgotForm", "resetForm", "changeForm", "resendForm"]:
            self.assertIn(f'id="{key}"', h)
        self.assertNotIn('id="loginKey"', h)

    def test_dom_identifiers(self):
        h = (WEB / "index.html").read_text()
        js = (WEB / "js/app.js").read_text()
        ids = re.findall(r'\bid="([^"]+)"', h)
        refs = re.findall(r"\$\(['\"]([A-Za-z0-9_-]+)['\"]\)", js)
        self.assertEqual(len(ids), len(set(ids)), "Duplikált HTML id")
        self.assertFalse(set(refs) - set(ids), f"Hiányzó HTML id: {set(refs)-set(ids)}")

    def test_identity_api(self):
        source = (API / "Controllers/AuthController.cs").read_text()
        for route in ["register","login","csrf","verify-email","resend-confirmation","forgot-password","reset-password","change-password","logout","me"]:
            self.assertIn('"'+route+'"', source)
        self.assertIn("GenerateEmailConfirmationTokenAsync", source)
        self.assertIn("CheckPasswordSignInAsync", source)

    def test_credential_controls(self):
        p = (API / "Program.cs").read_text()
        self.assertIn("UseAuthentication()", p)
        self.assertIn("UseAuthorization()", p)
        self.assertIn("AddAntiforgery", p)
        self.assertIn("UseCors", p)
        self.assertIn("UseRateLimiter", p)
        self.assertIn("RequireConfirmedEmail = true", p)
        self.assertIn("PersistKeysToFileSystem", p)
        self.assertIn("UseSqlServer", p)

    def test_csrf_frontend(self):
        js=(WEB / "js/app.js").read_text()
        for token in ["X-CSRF-TOKEN", "ensureCsrf()", "xhr.setRequestHeader", "csrfToken=null"]:
            self.assertIn(token, js)
        self.assertNotIn("meetingKey:$",js)

    def test_tenant_separation(self):
        s=(API / "Identity/TenantProvisioner.cs").read_text()
        self.assertIn('"web-" + user.Id',s)
        self.assertIn('ProtectedTenantKey',s)
        self.assertIn('tenant_api_key',s)
        self.assertIn('CreateProtector(',s)

    def test_sample_config_valid_json(self):
        c=json.loads((API/"private.example/meetingnotes.auth.example.json").read_text())
        self.assertIn('MeetingNotesSql',c['ConnectionStrings'])
        self.assertIn('Host',c['MeetingNotes']['Email'])
        origins=json.loads((API/'api-frontend-cors.json').read_text())
        self.assertEqual(origins['MeetingNotes']['AllowedFrontendOrigins'],["http://localhost:5500"])

    def test_private_not_bundled(self):
        self.assertFalse((API / "private").exists())
        self.assertNotIn("ApiKey:", (WEB / "js/config.js").read_text())

    def test_old_api_capabilities_remain(self):
        for cls in ["AiController.cs","MeetingsController.cs","PeopleController.cs","SpeakerIdentificationController.cs","SystemController.cs"]:
            self.assertTrue((API/"Controllers"/cls).exists())
        for feature in ["/meetings/","new EventSource", "sendMultipart", "loadPeople", "suggestPeople"]:
            self.assertIn(feature, (WEB/'js/app.js').read_text())

if __name__=='__main__': unittest.main()
