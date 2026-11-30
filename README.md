> A 2026. november 16-i új kiírás szerinti beadandó a **W04 – Két megbeszélés összehasonlítása**.
> A küldésre összeállított csomag a [beadando/W04_Csizik_Viktor_CMXKLC.zip](beadando/W04_Csizik_Viktor_CMXKLC.zip)

## Indítás demó módban

A futtatáshoz .NET 10 SDK és egy böngésző kell. A projekt az ASP.NET Core beépített Blazor Server funkcióit használja. A repó gyökérmappájában futtasd:

```sh
dotnet run --project BlazorW04 -- --Demo=true
```

Nyisd meg a [helyi oldalt](http://127.0.0.1:3000), majd kattints a **Minta betöltése** gombra. A demó előre megadott szöveget használ, amit az oldal külön jelöl.

## Valódi átirat készítése és exportálása macOS-en

Az indításhoz .NET 10 SDK és a helyben telepített OmegaAI szükséges. Ha már megvan a `MeetingNotesAPI_NET10/MeetingNotesAPI/private/meetingnotes.secrets.json` fájl, nyiss három terminált a repó gyökérmappájában, és indítsd el a szolgáltatásokat ebben a sorrendben:

1. **OmegaAI**

   ```sh
   ./tools/OmegaAI_Install_API/inditas-macos.sh
   ```

2. **MeetingNotesAPI**

   ```sh
   cd MeetingNotesAPI_NET10/MeetingNotesAPI
   dotnet run --no-launch-profile -- --urls http://127.0.0.1:5200
   ```

3. **Blazor**

   ```sh
   export MEETING_API_KEY="$(plutil -extract MeetingNotes.Clients.0.ClientKey raw -o - MeetingNotesAPI_NET10/MeetingNotesAPI/private/meetingnotes.secrets.json)"
   export MEETING_API_URL=http://127.0.0.1:5200
   dotnet run --project BlazorW04
   ```

A terminálok maradjanak nyitva. Mindegyik szolgáltatást a saját termináljában állíthatod le a `Ctrl+C` billentyűkkel.

1. Nyisd meg a [MeetingNotesAPI Swaggert](http://127.0.0.1:5200/swagger). Az `X-Meeting-Key` mezőbe a `MeetingNotesAPI_NET10/MeetingNotesAPI/private/meetingnotes.secrets.json` fájlban lévő `ClientKey` értéket másold. A kulcsot ne tedd a forráskódba vagy a bemutatóba.
2. A `POST /api/meetings` végponton töltsd fel a [mesterséges magyar teszthangot](bemutato/teszthang.mp3). Adj meg címet és időpontot, például `2026-11-10T10:00:00+01:00`. A `Diarize` és a `Summarize` legyen `false`. A HTTP 202 válaszból másold ki az `id` mezőt.
3. A `GET /api/meetings/{id}` végponton ellenőrizd az állapotot. Ha `completed`, nyisd meg a [Blazor oldalt](http://127.0.0.1:3000), írd be az azonosítót, és kattints az **Átirat betöltése** gombra. Mindkét exportgomb elérhető lesz.

A demó tesztesetei Chrome-ban sikeresek voltak. A teljes láncot is ellenőriztük a mellékelt mesterséges hanggal. A MeetingNotesAPI HTTP 202 választ adott, a Whisper elkészítette az átiratot, a Chrome-ból mentett TXT és a JSON átiratmezője pedig egyezett az API válaszával. Ismeretlen azonosítónál az API 404-et adott, és a Blazor letiltotta a letöltést.
