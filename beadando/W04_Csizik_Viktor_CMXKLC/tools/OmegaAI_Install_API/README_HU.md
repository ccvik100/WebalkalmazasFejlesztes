# OmegaAI v1.7.4-rc2 – GDE MeetingNotes egykulcsos kiadás

**Helyi Windows:** `C:\OmegaAI` · REST API: `http://127.0.0.1:8768` · Ollama: `http://127.0.0.1:11434`.

- `TELEPITES.bat CHECK`, majd `TELEPITES.bat INSTALL`.
- `INDITAS_QWEN_8B.bat` vagy `INDITAS_QWEN_4B.bat` – egyszerre csak egy.
- `ESZKOZOK.bat` a Qwen, Whisper, munkasor és hardver tesztelésére.
- `ADATOK_TAKARITASA.bat` régi feladatok / tesztfájlok biztonságos törlésére (leállított szolgáltatás mellett).
- Az OmegaAI `config/api-key.txt` titkát a .NET API `private/meetingnotes.secrets.json` fájljának `MeetingNotes.OmegaAi.ApiKey` mezőjével kell egyeztetni.
- Nincs külön TenantID vagy X-Tenant-Key. A szerver belső X-Owner-Id azonosítója nem titok, nem kell beírni a HTML5 alkalmazásba.

Az új forráscsomag bevezetése előtt a Windowsos teljes modellteszt és a .NET 10 build kötelező. A korábbi tenant-biztosítékok és régi adatok nem kerülnek át automatikusan.

## Szerkeszthető promptok és résztvevőlista

A promptok a `prompts/*.txt` fájlokban találhatók. A résztvevőlista
csak az eredeti átiratban igazolható személyneveket és SPEAKER címkéket
tartalmazhat. Részletek: `docs/PROMPTOK_HASZNALATA_HU.md`.
