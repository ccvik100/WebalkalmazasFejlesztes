# GDE MeetingNotesAPI .NET 10 — SQLite változat

**A ZIP csak a módosított API forrását és telepítési szkriptjeit tartalmazza.** A külön HTML5 weboldalt és az OmegaAI modellt nem módosítottuk.

## Gyorsindítás Windows alatt

1. Telepítsd a **.NET 10 SDK**-t (fejlesztői/publish gép), illetve IIS üzemhez a .NET 10 Hosting Bundle csomagot a szerverre.
2. Az API mappájában indítsd el a `GYORS_PUBLISH.bat` fájlt. Az elkészült `publish\MeetingNotesAPI` mappát másold az API IIS-webhelyére. **Ne töröld és ne írd felül a szerver meglévő `private` mappáját.**
3. A szerveren az API saját `private` mappájának és benne az SQLite fájlnak írhatónak kell lennie az IIS alkalmazáskészlet fiókja számára. A `private` mappa nem lehet nyilvánosan letölthető webkönyvtár.
4. Az első API-indítás, vagy a fióklétrehozó BAT automatikusan létrehozza a `private\meetingnotes-auth.sqlite` adatbázist és az ASP.NET Identity táblákat.
5. A publikált API gyökerében (vagy helyi fejlesztésnél a forrásprojekt gyökerében) futtasd a **`09_UJ_FELHASZNALO.bat`** fájlt. Add meg az e-mail-címet és kétszer a jelszót. A létrehozott fiók e-mail címe helyi adminisztrátori létrehozás miatt automatikusan megerősített.
6. A bejelentkezést az opcionális **`10_LOGIN_TESZT.bat`** segítségével ellenőrizheted (API URL, e-mail-cím, jelszó). Ez CSRF-tokennel belép és a `/api/auth/me` végpontot is ellenőrzi.
7. Nyisd meg a **változatlan HTML5 oldalt**, és jelentkezz be ugyanazzal az e-mail-címmel és jelszóval. A HTML5 oldal már használja az `/api/auth/csrf`, `/api/auth/login`, `/api/auth/me` végpontokat és a hitelesített sütiket.

### Fontos biztonsági és kompatibilitási tudnivalók

- A **jelszó nincs a BAT-ba írva**, a PowerShell rejtve kéri be; a SQLite csak az Identity sózott jelszóhash-ét tárolja.
- A jelszó minimum 10 karakter; kis- és nagybetű, szám, speciális karakter szükséges.
- A BAT fióklétrehozás **helyi adminisztrátori művelet**, nem publikus HTTP-végpont. Ugyanazt az e-mail-címet nem hozza létre kétszer, meglévő jelszót nem ír felül.
- A HTML5 **regisztráció** füle továbbra is látszik, de a nyilvános regisztráció alapból **kikapcsolt** (`MeetingNotes:RegistrationEnabled=false`); az új fiókokat most a BAT-tal lehet felvenni.
- Az adatbázis fájlja az API telepítési gyökerének `private` könyvtárába kerül, az útvonal az `appsettings.json` `MeetingNotes:SqliteDatabaseFile` értékével felülírható; az útvonal lehet abszolút is.
- A régi `private/meetingnotes.auth.json` MS SQL-kapcsolati beállítása nem akadályozza az SQLite működését, de **a korábbi SQL felhasználók nem kerülnek át automatikusan**. A meglévő MS SQL-adatbázist a módosított API nem törli.
- A `private/meetingnotes.secrets.json` és a `private/dpkeys-oktatasi-v1/` mappa továbbra is szükséges a korábbi OmegaAI-hozzáférésekhez; **őrizd meg mindkettőt**.
- Ha az OmegaAI másik szerveren fut, ellenőrizd a szerveroldali OmegaAI URL-t és kulcsokat a privát konfigurációban. A HTML5 oldal ezzel nem foglalkozik.
- Az éles HTML5 `https://meetingnotes.omegacode.cloud` címe a már meglévő `api-frontend-cors.json` fájlban engedélyezett. A HTML5 `js/config.js` fájlja az éles API-t `https://meetingnotesapi.omegacode.cloud` címen keresi. Mindkét címhez érvényes HTTPS szükséges.
- Ne töltsd fel a szerver `private` könyvtárát a HTML5 webhelyre. Mentsd rendszeresen az SQLite fájlt és a Data Protection kulcsokat; nyitott SQLite adatbázist ne másolj egyszerű fájlmásolással backupnak (inkább SQLite online backup vagy leállított API).

### Ellenőrzés

- `GET /api/health/live` — API életjel.
- `GET /api/auth/csrf` — `csrfToken` JSON és antiforgery cookie.
- `POST /api/auth/login` — a HTML5 kliens jelszavas belépése, `X-CSRF-TOKEN` fejléc és cookie szükséges.
- `GET /api/auth/me` — belépett felhasználó adatainak lekérdezése.
- A többi API és az OmegaAI tenantkezelés változatlan maradt.

### Build állapot

A csomag **módosított .NET 10 forrás**, nem a régi DLL újracsomagolása. A célgépeden a `dotnet restore` / `dotnet publish` szükséges. A fordítást és élő HTTP-tesztet csak olyan környezetben lehet lefuttatni, ahol .NET 10 SDK és NuGet hozzáférés van.

### 2026-11-16 — MSB3027 / MSB3021 és NU1903 javítása

- A korábbi `09_UJ_FELHASZNALO.ps1` forrásprojekt esetén `dotnet run`-t hívott. Ez a már futó `bin\Debug\net10.0\MeetingNotesAPI.exe` felülírására törekedett, ezért `MSB3027 / MSB3021` hibával megállt.
- A javított szkript **publikált API esetén közvetlenül a DLL-t futtatja**, forrásprojekt esetén pedig **egyedi, ideiglenes `obj`/`bin`/`publish` könyvtárakba** készít `.NET 10` Release buildet `UseAppHost=false` beállítással. A futó API EXE-jét nem állítja le és nem írja felül.
- Az egyszeri CLI folyamat **az eredeti API gyökérkönyvtárából fut**, ezért a `private` konfigurációt és az SQLite fájlt ott keresi, ahol a normál API is. Az alkalmazás kiírja az SQLite-fájl **tényleges útvonalát**; éles telepítésnél ellenőrizd, hogy ez a szerveren használt adatbázis, és ne a OneDrive-on lévő forrásmásolat.
- A csomagok: `Microsoft.AspNetCore.Identity.EntityFrameworkCore 10.0.14`, `Microsoft.EntityFrameworkCore.Sqlite 10.0.14` és `SQLitePCLRaw.bundle_e_sqlite3 2.1.14`, így a régi sérülékeny `SQLitePCLRaw.lib.e_sqlite3 2.1.11` ne legyen kiválasztva a NuGet restore során.
- **Nem kell leállítani a már futó API-t** a BAT futtatásához. A SQLite rövid adatbázis-zárolása terhelés alatt ettől még lehetséges; ilyen esetben ellenőrizd a szerver terhelését és próbáld később újra. Azonos e-mail cím nem hozható létre kétszer.
- Az éles rendszerhez a BAT-ot **a szerver valódi, publikált API-könyvtárából** futtasd. Ha a fejlesztői `OneDrive\...\MeetingNotesAPI` forrásból futtatod, külön helyi SQLite-adatbázis jöhet létre, és az ott létrehozott felhasználó **nem fog automatikusan megjelenni** az éles HTML5 bejelentkezésénél.
- A `dotnet publish` futtatásához szükséges .NET 10 SDK és NuGet-elérés. A projekt célkeretrendszere továbbra is `net10.0` (nem váltottunk .NET 11-re).
- A javítás nem törli vagy írja felül a `private` mappa tartalmát, az SQLite felhasználókat, az OmegaAI kulcsokat és a Data Protection kulcsokat.

#### Gyors ellenőrzés

1. Futtasd a `09_UJ_FELHASZNALO.bat` fájlt a megfelelő API-könyvtárban. A végén `SIKER: ... létrejött` üzenetnek kell megjelennie.
2. Nézd meg a `[SQLite] Adatbazis:` sort, és ellenőrizd, hogy valóban a használt API `private\meetingnotes-auth.sqlite` fájljára mutat-e.
3. A `10_LOGIN_TESZT.bat` segítségével ellenőrizd az API-belépést a megfelelő URL-en, végül a HTML5 weboldalon.
4. A projekt könyvtárában ellenőrizd a csomagokat: `dotnet list package --vulnerable --include-transitive` (szükség esetén új restore után), és csak sikeres publish után frissítsd az éles API-t.
