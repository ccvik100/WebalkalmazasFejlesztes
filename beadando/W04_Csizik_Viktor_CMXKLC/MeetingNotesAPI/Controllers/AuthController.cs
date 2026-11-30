using System.ComponentModel.DataAnnotations;
using System.Text;
using System.Net.Mail;
using System.Text.Json;
using MeetingNotesAPI.Identity;
using Microsoft.AspNetCore.Antiforgery;
using Microsoft.AspNetCore.Identity;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.RateLimiting;
using Microsoft.AspNetCore.WebUtilities;

namespace MeetingNotesAPI.Controllers;

/// <summary>
/// SQLite-ben tárolt Identity felhasználók kezelése. A végpontok HTML5-nek,
/// későbbi Blazor Server-nek és – megfelelő bejelentkezési klienssel – mobilnak
/// is felhasználhatók. Nem azonosak az OmegaAI saját API-kulcsaival.
/// </summary>
[ApiController]
[Route("api/auth")]
[EnableRateLimiting("auth")]
public sealed class AuthController(UserManager<MeetingUser> users,
    SignInManager<MeetingUser> signIn, MeetingEmailSender mail,
    IAntiforgery antiforgery,
    IConfiguration config, ILogger<AuthController> logger) : ControllerBase
{
    public sealed record RegisterRequest([Required, EmailAddress] string Email,
        [Required, MinLength(10)] string Password, [Required, MaxLength(100)] string FullName);
    public sealed record LoginRequest([Required, EmailAddress] string Email, [Required] string Password);
    public sealed record TokenRequest([Required] string UserId, [Required] string Token);
    public sealed record EmailRequest([Required, EmailAddress] string Email);
    public sealed record ResetRequest([Required] string UserId, [Required] string Token,
        [Required, MinLength(10)] string NewPassword);
    public sealed record ChangeRequest([Required] string CurrentPassword, [Required, MinLength(10)] string NewPassword);

    /// <summary>CSRF-védelmi token az 5500-as portról futó különálló HTML5 frontendnek.</summary>
    [HttpGet("csrf")]
    public IResult Csrf()
    {
        // MIÉRT: A böngésző ezt a tokent küldi vissza X-CSRF-TOKEN fejlécként POST híváskor.
        var tokens = antiforgery.GetAndStoreTokens(HttpContext);
        Response.Headers.CacheControl = "no-store";
        return Results.Json(new { csrfToken = tokens.RequestToken });
    }

    /// <summary>Regisztráció SQLite Identity-be; ellenőrző e-mail küldése.</summary>
    [HttpPost("register")]
    public async Task<IResult> Register(RegisterRequest request, CancellationToken ct)
    {
        // MIÉRT: A regisztrációt az üzemeltető a konfigurációban kikapcsolhatja.
        if (!config.GetValue("MeetingNotes:RegistrationEnabled", false))
            return Results.Json(new { error = "A regisztráció jelenleg szünetel." }, statusCode: 403);
        // MIÉRT: SMTP nélkül nem ígérünk e-mail megerősítést; az API ezt külön hibaként jelzi.
        if (!mail.IsConfigured) return Results.Json(new { error = "Az SMTP még nincs beállítva a szerveren." }, statusCode: 503);
        var email = request.Email.Trim();
        // MIÉRT: Azonos e-maillel ne legyen duplikált fiók.
        var existing = await users.FindByEmailAsync(email);
        if (existing is not null) return Results.Ok(new { message = "Ha a címhez van feldolgozható regisztráció, e-mail érkezik." });
        // MIÉRT: Az új felhasználó még nem erősítette meg az e-mail címét.
        var user = new MeetingUser { UserName = email, Email = email, FullName = request.FullName.Trim() };
        // MIÉRT: A jelszót a Microsoft Identity hash-elve menti, nem nyílt szövegként.
        var result = await users.CreateAsync(user, request.Password);
        if (!result.Succeeded)
            return Results.BadRequest(new { error = "A regisztráció nem sikerült.", details = result.Errors.Select(e => e.Description) });
        try
        {
            // MIÉRT: Küldhető egyszer használható ellenőrző token (Data Protection kulcsokkal).
            var token = await users.GenerateEmailConfirmationTokenAsync(user);
            // MIÉRT: A token URL-biztos kódolást kap, hogy ne törje el az e-mailes linket.
            var safeToken = WebEncoders.Base64UrlEncode(Encoding.UTF8.GetBytes(token));
            await mail.SendLinkAsync(email, "E-mail-cím megerősítése", mail.Link("verify", user.Id, safeToken), ct);
        }
        catch (Exception ex) when (ex is SmtpException or HttpRequestException or InvalidOperationException)
        {
            logger.LogError(ex, "Nem sikerült elküldeni a regisztráció megerősítését.");
            return Results.Json(new { error = "Az e-mail küldése nem sikerült. SMTP ellenőrzése után használd a megerősítés újraküldése funkciót." }, statusCode: 503);
        }
        return Results.Ok(new { message = "A regisztrációt rögzítettük. Nézd meg az ellenőrző e-mailt." });
    }

    /// <summary>Az e-mailben kapott egyszer használható tokent ellenőrzi.</summary>
    [HttpPost("verify-email")]
    public async Task<IResult> Verify(TokenRequest req)
    {
        var user = await users.FindByIdAsync(req.UserId);
        if (user is null) return Results.BadRequest(new { error = "Érvénytelen vagy lejárt megerősítés." });
        string token;
        try { token = Encoding.UTF8.GetString(WebEncoders.Base64UrlDecode(req.Token)); }
        catch (FormatException) { return Results.BadRequest(new { error = "Érvénytelen token." }); }
        var result = await users.ConfirmEmailAsync(user, token);
        return result.Succeeded
            ? Results.Ok(new { message = "E-mail megerősítve. Most bejelentkezhetsz." })
            : Results.BadRequest(new { error = "Érvénytelen vagy lejárt megerősítés." });
    }

    /// <summary>Az ellenőrző e-mail ismételt kiküldése; nem árul el felhasználólétezést.</summary>
    [HttpPost("resend-confirmation")]
    public async Task<IResult> Resend(EmailRequest req, CancellationToken ct)
    {
        // MIÉRT: E-mail alapján keressük ki a belépő / visszaállítást kérő felhasználót.
        var user = await users.FindByEmailAsync(req.Email.Trim());
        if (user is not null && !user.EmailConfirmed && mail.IsConfigured)
        {
            try
            {
                var token = WebEncoders.Base64UrlEncode(Encoding.UTF8.GetBytes(await users.GenerateEmailConfirmationTokenAsync(user)));
                await mail.SendLinkAsync(user.Email!, "E-mail-cím megerősítése", mail.Link("verify", user.Id, token), ct);
            }
            catch (Exception ex) { logger.LogWarning(ex, "Az e-mail megerősítés újraküldése sikertelen."); }
        }
        return Results.Ok(new { message = "Ha a címhez van megerősítendő fiók, üzenetet küldünk." });
    }

    /// <summary>E-mail és jelszó ellenőrzése, majd biztonságos HttpOnly munkamenet.</summary>
    [HttpPost("login")]
    public async Task<IResult> Login(LoginRequest req, CancellationToken ct)
    {
        // MIÉRT: E-mail alapján keressük ki a belépő / visszaállítást kérő felhasználót.
        var user = await users.FindByEmailAsync(req.Email.Trim());
        if (user is null) return Results.Json(new { error = "Hibás e-mail-cím vagy jelszó." }, statusCode: 401);
        // MIÉRT: Ellenőrizzük a hash-elt jelszót, és sikertelen próbálkozáskor zárolási számláló nő.
        var checkedPassword = await signIn.CheckPasswordSignInAsync(user, req.Password, lockoutOnFailure: true);
        if (checkedPassword.IsLockedOut) return Results.Json(new { error = "Túl sok próbálkozás. Próbáld újra később." }, statusCode: 423);
        if (checkedPassword.IsNotAllowed) return Results.Json(new { error = "Előbb erősítsd meg az e-mail-címedet." }, statusCode: 403);
        if (!checkedPassword.Succeeded) return Results.Json(new { error = "Hibás e-mail-cím vagy jelszó." }, statusCode: 401);
        // A belépéshez nem szükséges az OmegaAI rendelkezésre állása.
        // A személyes hangprofil-tárat a middleware később, az ELSŐ AI-hívásnál
        // hozza létre; így Qwen/pyannote leálláskor is működik a bejelentkezés.
        // MIÉRT: A sikeres bejelentkezés HttpOnly Identity-sütit ad a böngészőnek.
        await signIn.SignInAsync(user, isPersistent: false);
        return Results.Ok(new { authenticated = true, client = user.FullName, email = user.Email });
    }

    /// <summary>Jelenlegi bejelentkezett felhasználó; a cookie automatikusan érkezik.</summary>
    [HttpGet("me")]
    public async Task<IResult> Me()
    {
        var user = await users.GetUserAsync(User);
        if (user is null || !user.EmailConfirmed) return Results.Unauthorized();
        return Results.Ok(new { authenticated = true, client = user.FullName, email = user.Email });
    }

    /// <summary>Az alkalmazás belépési sütijének érvénytelenítése.</summary>
    [HttpPost("logout")]
    public async Task<IResult> Logout()
    {
        await signIn.SignOutAsync();
        return Results.Ok(new { signedOut = true });
    }

    /// <summary>Elfelejtett jelszó – visszaállítási hivatkozás e-mailben.</summary>
    [HttpPost("forgot-password")]
    public async Task<IResult> Forgot(EmailRequest req, CancellationToken ct)
    {
        // MIÉRT: E-mail alapján keressük ki a belépő / visszaállítást kérő felhasználót.
        var user = await users.FindByEmailAsync(req.Email.Trim());
        if (user is not null && user.EmailConfirmed && mail.IsConfigured)
        {
            try
            {
                var token = WebEncoders.Base64UrlEncode(Encoding.UTF8.GetBytes(await users.GeneratePasswordResetTokenAsync(user)));
                await mail.SendLinkAsync(user.Email!, "Jelszó visszaállítása", mail.Link("reset", user.Id, token), ct);
            }
            catch (Exception ex) { logger.LogWarning(ex, "A jelszó-visszaállító levél nem kézbesíthető."); }
        }
        return Results.Ok(new { message = "Ha a címhez tartozik fiók, visszaállító e-mail érkezik." });
    }

    /// <summary>Érvényes visszaállító tokennel új jelszó beállítása.</summary>
    [HttpPost("reset-password")]
    public async Task<IResult> Reset(ResetRequest req)
    {
        var user = await users.FindByIdAsync(req.UserId);
        if (user is null) return Results.BadRequest(new { error = "Érvénytelen vagy lejárt hivatkozás." });
        string token;
        try { token = Encoding.UTF8.GetString(WebEncoders.Base64UrlDecode(req.Token)); }
        catch (FormatException) { return Results.BadRequest(new { error = "Érvénytelen token." }); }
        var result = await users.ResetPasswordAsync(user, token, req.NewPassword);
        return result.Succeeded
            ? Results.Ok(new { message = "A jelszót megváltoztattuk. Jelentkezz be." })
            : Results.BadRequest(new { error = "A visszaállítás nem sikerült.", details = result.Errors.Select(e=>e.Description) });
    }

    /// <summary>A bejelentkezett felhasználó jelszavának megváltoztatása.</summary>
    [HttpPost("change-password")]
    public async Task<IResult> Change(ChangeRequest req)
    {
        var user = await users.GetUserAsync(User);
        if (user is null) return Results.Unauthorized();
        // MIÉRT: A rendszer a régi jelszót is ellenőrzi, mielőtt az újat elmenti.
        var changed = await users.ChangePasswordAsync(user, req.CurrentPassword, req.NewPassword);
        if (!changed.Succeeded)
            return Results.BadRequest(new { error = "Jelszócsere sikertelen.", details = changed.Errors.Select(e=>e.Description) });
        // MIÉRT: A már bejelentkezett munkamenet biztonsági bélyegét frissíti.
        await signIn.RefreshSignInAsync(user);
        return Results.Ok(new { message = "A jelszavad megváltozott." });
    }
}
