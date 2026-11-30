# OmegaAI – szerkeszthető összesítő-promptok

**Csomag:** GDE MeetingNotes / OmegaAI 1.7.4-rc2 – TXT prompt és személylista javítás.

## 1. Hol találhatók?

Telepítés után a sablonok a `C:\OmegaAI\prompts\` mappában találhatók,
**UTF-8 kódolású `.txt` fájlokként**. Szerkeszthetők például Windows
Jegyzettömbbel vagy Visual Studio Code-dal. Nem kell hozzá Python-kódot
módosítani és nem kell újra buildelni.

| Fájlnév | Szerepe |
|---|---|
| `system_8b.txt` | A 8B modell általános rendszerszabályai |
| `system_4b.txt` | A 4B modell általános rendszerszabályai, JSON-kimenettel |
| `note.txt` | Hosszú átirat részeinek tényszerű kivonata |
| `compact.txt` | A részkivonatok összevonása |
| `section_8b.txt` | A 8B modell fejezetenkénti összesítője |
| `section_4b.txt` | A 4B modell fejezetenkénti JSON-promptja |
| `instruction_01.txt` – `instruction_08.txt` | A nyolc fejezet konkrét utasítása |
| `json_extra_01.txt` – `json_extra_08.txt` | A 4B modell fejezetenkénti további szabályai |
| `direct_note.txt`, `direct_summary.txt`, `direct_format.txt` | A közvetlen `/v1/summaries` API sablonjai |

**Személyek:** `instruction_02.txt`, `json_extra_02.txt`, illetve az általános
`system_8b.txt` / `system_4b.txt` szabályai fontosak. A promptot a felhasználó
szabadon tovább finomíthatja, de a program **a végén külön ellenőrzi** a
résztvevőlistát: az eredeti átiratban szereplő SPEAKER-azonosítók vagy az
átiratban igazolható, névszerű személynevek szerepelhetnek, semmi más.

## 2. Prompt módosítása

1. Készíts másolatot a módosítandó `.txt` fájlról.
2. Szerkeszd, mentsd el UTF-8 kódolással; a fájlnevet ne változtasd meg.
3. A `{{TITLE}}`, `{{FACTS}}`, `{{HEADING}}`, `{{INSTRUCTION}}`,
   `{{JSON_EXAMPLE}}` és egyéb `{{...}}` sablonváltozókat tartsd meg,
   ha a fájlban előfordulnak. A JSON mezőneveket ne írd át; ezek az API
   belső adatszerkezetéhez kapcsolódnak.
4. Új összesítésnél a rendszer újraolvassa a `.txt` fájlokat.
   **Meglévő kész összesítő** esetén a
   `POST /v1/jobs/{job_id}/regenerate-summary` végpontot kell meghívni,
   a megfelelő `X-Api-Key` és `X-Owner-Id` fejlécekkel.
5. A megváltozott promptok ellenőrzőösszege eltér: korábbi rész-összesítő
   checkpointok nem keverednek az új szövegezéssel.

## 3. Elvárt résztvevőlista

Például a következő átiratból:

```text
SPEAKER_01: Az ülést megnyitom.
SPEAKER_02: A játszótér régi.
SPEAKER_03: Kovács Péter is jelen volt.
```

A személyek mezője legfeljebb így jelenhet meg:

```text
- SPEAKER_01
- SPEAKER_02
- SPEAKER_03
- Kovács Péter
```

A „Kovács Péter” szöveg csak akkor kerülhet be, ha a modell valóban
személynévként emeli ki **és** az átiratban szerepel. A rendszer nem
állapít meg önkényesen személyazonosságot; névvel helyettesíteni egy
`SPEAKER_XX` címkét akkor biztonságos, ha az átiratban már így szerepel
(például a korábban jóváhagyott beszélőnév-hozzárendelés miatt).

## 4. Telepítés meglévő C:\OmegaAI környezetre

A teljes kiadásból: állítsd le az OmegaAI 8768-as szolgáltatását, bontsd
ki a ZIP-et a `C:\OmegaAI` mappán **kívül**, majd futtasd a csomag
`GYORS_FRISSITES.bat` fájlját. A fájlok biztonsági másolata a
`C:\OmegaAI\backups\...` mappába kerül. A korábban módosított promptokat
a gyorsfrissítő nem írja felül. Ezután indítsd el az OmegaAI-t.

A kisebb, csak módosításokat tartalmazó csomagból: bontsd ki a ZIP-et
külön mappába, majd futtasd a `PROMPT_JAVITAS_TELEPITES.bat` fájlt.
Ez csak a javított programfájlokat másolja át és a hiányzó TXT-ket
hozza létre, az összes többi meglévő állományt meghagyja.

**Figyelem:** A Python tesztek modellek nélkül futnak, a tényleges
Ollama/Whisper/pyannote és Windows PowerShell futtatás ezen a környezeten
nem volt végrehajtható. Telepítés után készíts egy rövid próbaösszesítőt.
