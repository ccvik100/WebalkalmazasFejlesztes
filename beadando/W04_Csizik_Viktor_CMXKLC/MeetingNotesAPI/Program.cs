// MeetingNotesAPI .NET 10: önálló REST-kiszolgáló, nem tartalmaz HTML5/Blazor fájlokat.
// Az SQLite az Identity felhasználói adatbázisa, az OmegaAI külön AI backend.
using System.Threading.RateLimiting;
using MeetingNotesAPI.Identity;
using MeetingNotesAPI.Infrastructure;
using MeetingNotesAPI.Models;
using Microsoft.AspNetCore.Antiforgery;
using Microsoft.AspNetCore.DataProtection;
using Microsoft.AspNetCore.Http.Features;
using Microsoft.AspNetCore.Identity;
using Microsoft.AspNetCore.RateLimiting;
using Microsoft.EntityFrameworkCore;
using Microsoft.Data.Sqlite;
using Microsoft.Extensions.Options;

// A builder összegyűjti a konfigurációt és a szolgáltatásokat, amelyekből az API felépül.
var builder = WebApplication.CreateBuilder(args);
// A gépen maradó két privát konfigurációból olvassuk az OmegaAI, SMTP és opcionális SQLite beállításait.
// A JSON-fájlok NEM kerülnek a megosztható forráskódba és a publish csomagba.
// Teljes elérési út: így az IIS indítási munkakönyvtárától függetlenül működik.
builder.Configuration.AddJsonFile(Path.Combine(builder.Environment.ContentRootPath, "private", "meetingnotes.secrets.json"), optional: true, reloadOnChange: true);
// Opcionális SQLite-fájlútvonal, regisztráció és SMTP: a szerver saját beállítása.
builder.Configuration.AddJsonFile(Path.Combine(builder.Environment.ContentRootPath, "private", "meetingnotes.auth.json"), optional: true, reloadOnChange: true);
// Külön HTML5/Blazor frontend megengedett eredetei.
builder.Configuration.AddJsonFile(Path.Combine(builder.Environment.ContentRootPath, "api-frontend-cors.json"), optional: true, reloadOnChange: true);
// A MeetingNotes JSON-szekciót típusos C# beállításokként érjük el a vezérlőkből.
builder.Services.Configure<MeetingOptions>(builder.Configuration.GetSection("MeetingNotes"));

// Identity: ASP.NET Core Identity SQLite-ban, külön SQL Server nélkül.
// A fájl alapértelmezés szerint a telepítés saját private könyvtárában keletkezik.
// Az abszolút elérési út IIS alatt sem függ a futtatás aktuális munkakönyvtárától.
// A korábbi MS SQL kapcsolatot nem használjuk és az MS SQL adatait nem módosítjuk.
var configuredSqliteFile = builder.Configuration["MeetingNotes:SqliteDatabaseFile"];
if (string.IsNullOrWhiteSpace(configuredSqliteFile))
    configuredSqliteFile = Path.Combine("private", "meetingnotes-auth.sqlite");
var sqliteFile = Path.GetFullPath(Path.IsPathRooted(configuredSqliteFile)
    ? configuredSqliteFile
    : Path.Combine(builder.Environment.ContentRootPath, configuredSqliteFile));
Directory.CreateDirectory(Path.GetDirectoryName(sqliteFile)!);
var sqliteConnection = new SqliteConnectionStringBuilder
{
    DataSource = sqliteFile,
    Mode = SqliteOpenMode.ReadWriteCreate,
    DefaultTimeout = 15,
    ForeignKeys = true
}.ToString();
builder.Services.AddDbContext<MeetingNotesAuthDbContext>(db => db.UseSqlite(sqliteConnection));

// ===== EGYSZERŰ OKTATÁSI ÜZEMMÓD / IIS STARTUP-JAVÍTÁS =====
// Az ASP.NET Core Identity bejelentkezési sütikhez, az email-tokenekhez és
// az OmegaAI tenantkulcs védelméhez használja a Data Protection szolgáltatást.
// EZT A SZOLGÁLTATÁST NEM TÖRÖLJÜK, mert nélküle a login nem működne.
//
// KORÁBBI HIBA: ProtectKeysWithDpapi() a Windows felhasználói profilhoz kötötte
// a kulcsokat. A Rackforest IIS más identitással futott -> DPAPI hiba -> HTTP 503.
//
// MOST: önálló, tartós kulcskönyvtár az aktuális telepítés saját private mappájában.
// Nem használunk Windows DPAPI-t, tehát az IIS-profil külön beállítása nem kell.
// Az új név szándékos: nem olvassuk újra a korábbi, visszafejthetetlen DPAPI-XML-t.
// A régi private/dpkeys mappát és az MS SQL felhasználókat NEM töröljük.
// FONTOS: a kulcsfájlok nincsenek külön lemeztitkosítva; az NTFS jogosultságok
// védik őket. A private mappa nem publikus és nem másolható a HTML frontendbe.
// Készíts erről a mappáról biztonsági mentést: ezen múlik, hogy újraindítás után
// a már kiadott bejelentkezési sütik / tokenek és a tenantkulcsok olvashatók-e.
var dpDirectory = Path.Combine(builder.Environment.ContentRootPath,
    "private", "dpkeys-oktatasi-v1");
Directory.CreateDirectory(dpDirectory);
builder.Services.AddDataProtection()
    .SetApplicationName("MeetingNotesAPI.Auth.Shared.v1")
    .PersistKeysToFileSystem(new DirectoryInfo(dpDirectory));
// NINCS ProtectKeysWithDpapi(): a Rackforest IIS-profil hibáját így kerüljük el.
// ===== DATA PROTECTION VÉGE =====

// A Microsoft Identity kezeli a jelszó-hash-t, e-mail-megerősítést és zárolást.
builder.Services.AddIdentity<MeetingUser, IdentityRole>(opt =>
{
    opt.User.RequireUniqueEmail = true;
    opt.SignIn.RequireConfirmedEmail = true;
    opt.Password.RequiredLength = 10;
    opt.Password.RequireDigit = true;
    opt.Password.RequireLowercase = true;
    opt.Password.RequireUppercase = true;
    opt.Password.RequireNonAlphanumeric = true;
    opt.Lockout.MaxFailedAccessAttempts = 5;
    opt.Lockout.DefaultLockoutTimeSpan = TimeSpan.FromMinutes(15);
    opt.Lockout.AllowedForNewUsers = true;
}).AddEntityFrameworkStores<MeetingNotesAuthDbContext>().AddDefaultTokenProviders();
builder.Services.Configure<DataProtectionTokenProviderOptions>(opt => opt.TokenLifespan = TimeSpan.FromHours(24));
// A böngésző jelszót nem kap vissza: a szerver HttpOnly cookie-t ad.
builder.Services.ConfigureApplicationCookie(opt =>
{
    opt.Cookie.Name = "MeetingNotes.Identity";
    opt.Cookie.HttpOnly = true;
    opt.Cookie.SameSite = SameSiteMode.Lax; // localhost:5500 és localhost:5200 azonos site
    opt.Cookie.SecurePolicy = CookieSecurePolicy.SameAsRequest; // élesben kötelező HTTPS
    opt.Cookie.Path = "/api";
    opt.ExpireTimeSpan = TimeSpan.FromHours(8);
    opt.SlidingExpiration = true;
    opt.Events.OnRedirectToLogin = context => { context.Response.StatusCode = 401; return Task.CompletedTask; };
    opt.Events.OnRedirectToAccessDenied = context => { context.Response.StatusCode = 403; return Task.CompletedTask; };
});

// Külön frontend eredetek: hitelesített sütikkel nem használunk '*' CORS-t.
var frontendOrigins = builder.Configuration.GetSection("MeetingNotes:AllowedFrontendOrigins").Get<string[]>()
                      ?? Array.Empty<string>();
builder.Services.AddCors(opt => opt.AddPolicy("MeetingNotesFrontend", policy =>
{
    if (frontendOrigins.Length > 0)
        policy.WithOrigins(frontendOrigins).AllowAnyHeader()
              .WithMethods("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS").AllowCredentials();
}));

// CSRF: a szerver külön tokenpárt ad az /api/auth/csrf GET hívásra.
// CSRF token: a böngészőből indított módosító kérések hiteles védelme.
builder.Services.AddAntiforgery(opt =>
{
    opt.HeaderName = "X-CSRF-TOKEN";
    opt.Cookie.Name = "MeetingNotes.Antiforgery";
    opt.Cookie.HttpOnly = true;
    opt.Cookie.SameSite = SameSiteMode.Lax;
    opt.Cookie.SecurePolicy = CookieSecurePolicy.SameAsRequest;
});

// Belépési/regisztrációs próbálkozások korlátozása brute-force ellen.
builder.Services.AddRateLimiter(opt =>
{
    opt.RejectionStatusCode = 429;
    opt.AddPolicy("auth", context => RateLimitPartition.GetFixedWindowLimiter(
        context.Connection.RemoteIpAddress?.ToString() ?? "unknown", _ => new FixedWindowRateLimiterOptions
        {
            PermitLimit = 15, Window = TimeSpan.FromMinutes(10), QueueLimit = 0,
            AutoReplenishment = true
        }));
});

// Felhasználónként külön OmegaAI hangtár/tenant regisztráció.

// SMTP levélküldés a regisztráció és jelszó-helyreállítás számára.
builder.Services.AddTransient<MeetingEmailSender>();


builder.Services.AddHttpClient<OmegaAiGateway>(client => client.Timeout = Timeout.InfiniteTimeSpan);
// A Controllers mappában megírt API végpontokat kapcsoljuk be.
builder.Services.AddControllers();
// Jogosultságok ellenőrzése a végpontokban.
builder.Services.AddAuthorization();
// A Swagger így látja a regisztrált útvonalakat.
builder.Services.AddEndpointsApiExplorer();
// Interaktív Swagger: az órán a REST-végpontokat itt lehet kipróbálni.
builder.Services.AddSwaggerGen(swagger =>
{
    var doc = Path.Combine(AppContext.BaseDirectory, "MeetingNotesAPI.xml");
    if (File.Exists(doc)) swagger.IncludeXmlComments(doc);
});
var maxMb = Math.Clamp(builder.Configuration.GetValue("MeetingNotes:MaxUploadMb", 100), 1, 1000);
builder.WebHost.ConfigureKestrel(o => o.Limits.MaxRequestBodySize = (long)(maxMb + 10) * 1024 * 1024);
builder.Services.Configure<FormOptions>(o => o.MultipartBodyLengthLimit = (long)(maxMb + 10) * 1024 * 1024);

// A konfigurált komponensekből összeáll a futó REST alkalmazás.
var app = builder.Build();
// Első indításkor létrehozza a SQLite fájlt és a szabványos Identity táblákat.
// A korábbi MS SQL felhasználókat nem másolja át automatikusan; az ottani adatok érintetlenek.
// Meglévő SQLite adatbázis sémaváltoztatásához később EF migráció szükséges.
using (var scope = app.Services.CreateScope())
{
    var db = scope.ServiceProvider.GetRequiredService<MeetingNotesAuthDbContext>();
    await db.Database.EnsureCreatedAsync();
    // Meglévő Identity SQLite DB esetén az EnsureCreated nem hozza létre az új táblát.
    // Ezért a job-tulajdonosi nyilvántartást idempotensen külön is létrehozzuk.
    await db.Database.ExecuteSqlRawAsync(@"CREATE TABLE IF NOT EXISTS MeetingJobs (
        Id TEXT NOT NULL PRIMARY KEY,
        OwnerId TEXT NOT NULL,
        Title TEXT NOT NULL DEFAULT '',
        CreatedAtUtc TEXT NOT NULL);");
    await db.Database.ExecuteSqlRawAsync(
        "CREATE INDEX IF NOT EXISTS IX_MeetingJobs_OwnerId ON MeetingJobs (OwnerId);");
}

// ============================================================================
// ÚJ FELHASZNÁLÓ BIZTONSÁGOS LÉTREHOZÁSA – NEM HTTP-VÉGPONT!
// A 09_UJ_FELHASZNALO.bat helyi PowerShellben bekéri az e-mailt és a jelszót,
// majd környezeti változóként adja át ennek az egyszeri CLI módnak.
// Így a jelszó nem kerül CLI argumentumba, BAT-fájlba vagy HTTP-kérésbe.
// A UserManager adaptív, sós jelszóhash-sel menti a SQLite fiókot.
// A helyi üzemeltető által létrehozott fiók e-mailje megerősítettnek számít.
if (args.Contains("--create-user", StringComparer.OrdinalIgnoreCase))
{
    // Az operator ellenorizheti, hogy a fiok pontosan melyik SQLite fajlba kerul.
    Console.WriteLine($"[SQLite] Adatbazis: {sqliteFile}");
    var email = Environment.GetEnvironmentVariable("MEETINGNOTES_NEW_USER_EMAIL")?.Trim();
    var password = Environment.GetEnvironmentVariable("MEETINGNOTES_NEW_USER_PASSWORD");
    if (string.IsNullOrWhiteSpace(email) || string.IsNullOrWhiteSpace(password))
    {
        Console.Error.WriteLine("Add meg az e-mail címet és a jelszót a 09_UJ_FELHASZNALO.bat fájlban.");
        Environment.ExitCode = 2;
        return;
    }

    using var createScope = app.Services.CreateScope();
    var userManager = createScope.ServiceProvider.GetRequiredService<UserManager<MeetingUser>>();
    if (await userManager.FindByEmailAsync(email) is not null)
    {
        Console.Error.WriteLine("Ez az e-mail cím már szerepel az SQLite felhasználói adatbázisban. A jelszó nem változott.");
        Environment.ExitCode = 3;
        return;
    }
    var account = new MeetingUser
    {
        UserName = email,
        Email = email,
        EmailConfirmed = true,
        FullName = email.Split('@')[0]
    };
    var created = await userManager.CreateAsync(account, password);
    if (!created.Succeeded)
    {
        foreach (var problem in created.Errors)
            Console.Error.WriteLine($"Nem sikerült: {problem.Description}");
        Environment.ExitCode = 4;
        return;
    }
    Console.WriteLine($"SIKER: {email} létrejött az SQLite felhasználói adatbázisban.");
    Console.WriteLine("Belépés: a változatlan HTML5 oldalon e-mail címmel és jelszóval.");
    return; // Ebben az üzemmódban NEM indul el a HTTP-szerver.
}

// Oktatásnál alapból aktív Swagger; éles környezetben igény szerint kikapcsolható.
if (builder.Configuration.GetValue("MeetingNotes:EnableSwagger", true))
{
    app.UseSwagger();
    app.UseSwaggerUI(ui => ui.SwaggerEndpoint("/swagger/v1/swagger.json", "MeetingNotesAPI v1"));
}
// A URL-t a megfelelő végponttal párosítjuk.
app.UseRouting();
// A különálló HTML5/Blazor kliens CORS-szabályai.
app.UseCors("MeetingNotesFrontend");
// Aktiváljuk az előbb felvett belépési korlátokat.
app.UseRateLimiter();
// Azonosítjuk a munkamenet vagy API-kulcs tulajdonosát.
app.UseAuthentication();
// Ellenőrizzük, hogy a kérésnek van-e megfelelő jogosultsága.
app.UseAuthorization();

// Minden böngészős, adatot módosító kéréshez antiforgery token kell.
// A böngészős POST/PUT/DELETE kéréseket CSRF-token védi.
app.Use(async (ctx, next) =>
{
    var unsafeMethod = !(HttpMethods.IsGet(ctx.Request.Method) || HttpMethods.IsHead(ctx.Request.Method) ||
                         HttpMethods.IsOptions(ctx.Request.Method));
    if (ctx.Request.Path.StartsWithSegments("/api") && unsafeMethod)
    {
            var origin = ctx.Request.Headers["Origin"].ToString().TrimEnd('/');
            if (!string.IsNullOrWhiteSpace(origin))
            {
                var sameOrigin = $"{ctx.Request.Scheme}://{ctx.Request.Host}";
                if (!string.Equals(origin, sameOrigin, StringComparison.OrdinalIgnoreCase) &&
                    !frontendOrigins.Any(x => string.Equals(x.TrimEnd('/'), origin, StringComparison.OrdinalIgnoreCase)))
                {
                    ctx.Response.StatusCode = 403;
                    await ctx.Response.WriteAsJsonAsync(new { error = "Nem engedélyezett weboldal eredet." });
                    return;
                }
            }
            try { await ctx.RequestServices.GetRequiredService<IAntiforgery>().ValidateRequestAsync(ctx); }
            catch (AntiforgeryValidationException)
            {
                ctx.Response.StatusCode = 400;
                await ctx.Response.WriteAsJsonAsync(new { error = "Hiányzó/érvénytelen CSRF-token. Frissítsd az oldalt." });
                return;
            }
    }
    await next(ctx);
});

// Csak a bejelentkezett felhasználó Identity-cookie-ja jogosít API-műveletre.
app.UseMiddleware<ClientKeyMiddleware>();
// Nyilvánossá tesszük a regisztrált /api/... útvonalakat.
app.MapControllers();
// A gyökér URL a Swagger tanulói tesztfelületére vezet.
app.MapGet("/", () => Results.Redirect("/swagger"));
// IIS alatt az ASP.NET Core modul indítja és felügyeli ezt a folyamatot.
app.Run();
// Tesztekből is hivatkozható legyen az alkalmazás belépési pontja.
public partial class Program { }
