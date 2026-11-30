using System.Net;
using System.Net.Mail;
using System.Text;
using System.Text.Encodings.Web;

namespace MeetingNotesAPI.Identity;

/// <summary>
/// Valódi SMTP-küldés. Nincs ál-e-mail és a megerősítő token nem kerül
/// a böngésző válaszába. Fejlesztéshez Mailpit/MailHog SMTP is megadható.
/// </summary>
public sealed class MeetingEmailSender(IConfiguration config, ILogger<MeetingEmailSender> logger)
{
    private IConfigurationSection Opt => config.GetSection("MeetingNotes:Email");
    public bool IsConfigured => !string.IsNullOrWhiteSpace(Opt["Host"]) &&
                                !string.IsNullOrWhiteSpace(Opt["From"]);

    public async Task SendLinkAsync(string email, string subject, string link, CancellationToken ct)
    {
        if (!IsConfigured) throw new InvalidOperationException("SMTP nincs konfigurálva.");
        var from = Opt["From"]!;
        var body = "<html><body style='font-family:Arial,sans-serif;background:#f4f9f5;padding:24px'>" +
                   "<div style='max-width:560px;margin:auto;background:white;padding:28px;border-radius:16px'>" +
                   "<h2 style='color:#116637'>MeetingNotes</h2>" +
                   "<p>" + HtmlEncoder.Default.Encode(subject) + "</p>" +
                   "<p><a style='color:#116637;font-weight:bold' href='" + HtmlEncoder.Default.Encode(link) + "'>" +
                   "Megerősítés megnyitása</a></p>" +
                   "<p>Ha nem te kérted ezt, ne használd a hivatkozást.</p></div></body></html>";
        using var mail = new MailMessage(new MailAddress(from, "MeetingNotes", Encoding.UTF8), new MailAddress(email))
        {
            Subject = subject, Body = body, IsBodyHtml = true, SubjectEncoding = Encoding.UTF8, BodyEncoding = Encoding.UTF8
        };
        using var smtp = new SmtpClient(Opt["Host"], int.TryParse(Opt["Port"], out var port) ? port : 587)
        {
            EnableSsl = !string.Equals(Opt["StartTls"], "false", StringComparison.OrdinalIgnoreCase),
            DeliveryMethod = SmtpDeliveryMethod.Network,
            Timeout = 15000
        };
        if (!string.IsNullOrWhiteSpace(Opt["Username"]))
            smtp.Credentials = new NetworkCredential(Opt["Username"], Opt["Password"]);
        try { ct.ThrowIfCancellationRequested(); await smtp.SendMailAsync(mail, ct); }
        catch (Exception ex) when (ex is SmtpException or InvalidOperationException)
        {
            logger.LogError(ex, "A MeetingNotes SMTP-küldés sikertelen ({RecipientHost})", email.Split('@').LastOrDefault());
            throw;
        }
    }

    public string Link(string action, string userId, string encodedToken)
    {
        var frontend = config["MeetingNotes:FrontendBaseUrl"]?.TrimEnd('/');
        if (string.IsNullOrWhiteSpace(frontend) || !Uri.TryCreate(frontend, UriKind.Absolute, out var u) ||
            !(u.Scheme == Uri.UriSchemeHttps || (u.IsLoopback && u.Scheme == Uri.UriSchemeHttp)))
            throw new InvalidOperationException("FrontendBaseUrl érvényes HTTPS-cím vagy helyi HTTP lehet.");
        return $"{frontend}/?mode={Uri.EscapeDataString(action)}&uid={Uri.EscapeDataString(userId)}&token={Uri.EscapeDataString(encodedToken)}";
    }
}
