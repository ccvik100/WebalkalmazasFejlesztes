using MeetingNotesAPI.Identity;
using MeetingNotesAPI.Models;
using Microsoft.AspNetCore.Identity;
using Microsoft.EntityFrameworkCore;
using System.Security.Claims;

namespace MeetingNotesAPI.Infrastructure;
/// <summary>Csak bejelentkezett SQLite Identity felhasználó érheti el az /api/* műveleteket.</summary>
public sealed class ClientKeyMiddleware(RequestDelegate next)
{
    public const string ContextName = "MeetingNotes.Client";
    public async Task InvokeAsync(HttpContext context, UserManager<MeetingUser> users,
        MeetingNotesAuthDbContext db)
    {
        var path = context.Request.Path;
        if (!path.StartsWithSegments("/api") ||
            string.Equals(path.Value, "/api/health/live", StringComparison.OrdinalIgnoreCase) ||
            path.StartsWithSegments("/api/auth")) { await next(context); return; }
        var user = context.User.Identity?.IsAuthenticated == true
            ? await users.GetUserAsync(context.User) : null;
        if (user is null || !user.EmailConfirmed)
        {
            context.Response.StatusCode = 401;
            await context.Response.WriteAsJsonAsync(new { error = "Bejelentkezés szükséges." });
            return;
        }
        // A feldolgozás azonosítójának ismerete önmagában NEM jogosít az adatok olvasására.
        // Például: /api/meetings/{id}/segments, /identification/approve, DELETE /{id}.
        if (path.StartsWithSegments("/api/meetings") &&
            path.Value is { } fullPath)
        {
            var parts = fullPath.Split('/', StringSplitOptions.RemoveEmptyEntries);
            if (parts.Length >= 3)
            {
                var id = parts[2];
                var owns = await db.MeetingJobs.AsNoTracking().AnyAsync(x => x.Id == id && x.OwnerId == user.Id);
                if (!owns)
                {
                    context.Response.StatusCode = 404;
                    await context.Response.WriteAsJsonAsync(new { error = "Nincs ilyen saját feldolgozás." });
                    return;
                }
            }
        }
        context.Items[ContextName] = new ClientOptions { Name = user.FullName, OwnerId = user.Id };
        context.Response.Headers.CacheControl = "no-store";
        await next(context);
    }
}
public static class RequestClient
{
    public static ClientOptions Get(HttpContext context) =>
        context.Items[ClientKeyMiddleware.ContextName] as ClientOptions
        ?? throw new InvalidOperationException("Hiányzik a felhasználói hitelesítés.");
}
