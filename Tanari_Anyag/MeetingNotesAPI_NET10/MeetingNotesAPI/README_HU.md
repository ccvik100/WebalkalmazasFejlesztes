**OMEGAAI v1.7 KIEGÉSZÍTÉS:** Az átirat kész, de Qwen hiba miatt megszakadt feladat `POST /api/meetings/{id}/resume-summary` végponton folytatható. A válasz 202, a `/api/meetings/{id}` és az SSE események segítségével kövesd az eredményt. Hang újrafeltöltése nem szükséges.

# GDE_Meeting_Notes - MeetingNotesAPI (.NET 10)

**Ez csak az API**: a HTML5 és a későbbi Blazor Server, Kotlin, MAUI külön projektek.
Az API kapcsolatot tart az offline OmegaAI-val és a saját SQLite Identity felhasználói adatbázissal.

**Legutóbbi javítás:** a Rackforest IIS-en a Windows DPAPI meghiúsult.
A `Program.cs` már nem hív `ProtectKeysWithDpapi()`-t. A Data Protection megmarad
(a belépési süti és a regisztrációs tokenek miatt), de új kulcsokat tárol
`private/dpkeys-oktatasi-v1/` alatt. A korábbi `private/dpkeys/` érintetlen marad.

**SQLite verzió — teljes új telepítési útmutató: `OLVASD_EL_SQLITE_HU.md`.**

## Gyors telepítés

1. Helyi gépen: `GYORS_PUBLISH.bat`. Ha hibát jelez, ne telepítsd.
2. A `publish/MeetingNotesAPI` **tartalmát** másold a Rackforest szerver
   `E:\Projects\MeetingNotesAPI` mappájába. Ne töröld vagy írd felül a
   **szerveren lévő `private` mappát** (adatbázis és OmegaAI kulcsok).
3. Az IIS-ben indítsd újra az alkalmazáskészletet (Application Pool).
4. Próbáld ki: `https://meetingnotesapi.omegacode.cloud/api/health/live`
   majd `https://meetingnotesapi.omegacode.cloud/swagger`.

A szerveren a külön `ELLENORIZD_A_SZERVEREN.ps1` parancs ellenőrzi a
az SQLite adatbázis útvonalát és a `meetingnotes.secrets.json` meglétét, titkok kiírása nélkül.

## Melyik fájl mire való?

- `Program.cs`: szolgáltatásindítás, SQLite, hitelesítés, Swagger, CORS és CSRF; magyar oktatói kommentekkel.
- `Controllers/AuthController.cs`: regisztráció, e-mailes megerősítés, jelszó és belépés.
- `Controllers/MeetingsController.cs`: hangfeltöltés, sorállapot, átirat, összesítő.
- `Controllers/PeopleController.cs`: személyek és hangminták (maximum 20 / személy az OmegaAI-ban).
- `Controllers/SpeakerIdentificationController.cs`: beszélőazonosítási javaslatok és jóváhagyás.
- `Infrastructure/OmegaAiGateway.cs`: HTTP-hívások a helyben futó offline AI felé.
- `Infrastructure/ClientKeyMiddleware.cs`: bejelentkezett SQLite-felhasználó és feldolgozás tulajdonjogának ellenőrzése.
- `Identity/MeetingJob.cs`: felhasználónként elkülönített feldolgozások nyilvántartása.
- `private.example`: példák, éles jelszavak nélkül.

## FONTOS a régebbi felhasználókhoz

Az új kulcstár miatt a **régi munkamenetsütik lejárnak**. A régi MS SQL fiókok nem kerülnek automatikusan a SQLite-ba. Ha az MS SQL-ben
korábban már létrejött `ProtectedTenantKey`, annak feloldásához az
**eredeti, működő Data Protection kulcstárra van szükség**.
A régi kulcsokat nem törli a javítás, de automatikus átalakítás sincs.
Ha most indítod a tanfolyamot új regisztrációkkal, ilyen adat még nincs.

**Biztonság:** az új XML kulcsok nincsenek külön Windows-DPAPI-val titkosítva.
A `private` könyvtárhoz csak az IIS alkalmazáskészlet és az adminisztrátor férjen
hozzá; a mappa NEM publikálható statikus webfájlként. Készíts róla mentést.

Új SQLite felhasználót a `09_UJ_FELHASZNALO.bat` hoz létre. A login ellenőrzésére: `10_LOGIN_TESZT.bat`.

A .NET 10 fordítást a `GYORS_PUBLISH.bat` végzi a saját Windows gépeden.
