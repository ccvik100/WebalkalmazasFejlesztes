# OmegaAI v1.7.4-rc2 – Egykulcsos kiadás

A kezelt végfelhasználó bejelentkezése a .NET API/SQLite feladata. Az OmegaAI egyetlen `X-Api-Key` titkot használ. A .NET API kizárólag belső, nem titkos `X-Owner-Id` azonosítót továbbít a profilok elkülönítéséhez. Az előző `TenantID` és `X-Tenant-Key` API-végpontok megszűntek. Az új megbeszélések SQLite tulajdonosi táblába kerülnek, a weboldalon külön, megerősítéses Törlés művelet érhető el. A régi tenantadatok nem lesznek automatikusan átvéve.

Ez forráscsomag: a .NET 10 fordítást és a Windowsos AI-modelltesztet a célgépen kötelező elvégezni.
