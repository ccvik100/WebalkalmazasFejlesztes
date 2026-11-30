using System.Net;
using System.Text.Json.Serialization;

namespace BlazorW04.Services;

public record MeetingItem(string Id, string Title, string Time);
public record MeetingText(string Title, string StartedAt, string Text);
public class MeetingService : IDisposable
{
    private readonly HttpClient client;
    public bool Demo { get; }
    public MeetingService(IConfiguration configuration)
    {
        Demo = configuration.GetValue<bool>("Demo");
        client = new HttpClient(new HttpClientHandler { AllowAutoRedirect = false })
        {
            BaseAddress = new Uri(configuration["MEETING_API_URL"] ?? "http://127.0.0.1:5200"),
            Timeout = TimeSpan.FromSeconds(15)
        };
    }

    public async Task LoginAsync(string email, string password)
    {
        var csrf = await client.GetFromJsonAsync<Csrf>("/api/auth/csrf")
            ?? throw new InvalidDataException();
        using var request = new HttpRequestMessage(HttpMethod.Post, "/api/auth/login");
        request.Headers.Add("X-CSRF-TOKEN", csrf.CsrfToken);
        request.Content = JsonContent.Create(new { email, password });
        using var response = await client.SendAsync(request);
        response.EnsureSuccessStatusCode();
    }

    public async Task<List<MeetingItem>> ListAsync()
    {
        if (Demo)
            return [
                new("1", "Őszi gyűlés", "2026-11-18"),
                new("2", "Második gyűlés", "2026-11-19"),
                new("3", "Azonos szöveg", "2026-11-20"),
                new("4", "HTML próba", "2026-11-20"),
                new("5", "Feldolgozás alatt", "2026-11-20"),
                new("6", "Hiányzó eredmény", "2026-11-20")
            ];
        return await client.GetFromJsonAsync<List<MeetingItem>>("/api/meetings")
            ?? throw new InvalidDataException();
    }

    public async Task<MeetingText> LoadAsync(MeetingItem item)
    {
        if (Demo)
        {
            var text = item.Id switch
            {
                "1" or "3" => "Az őszi gyűlés csütörtökön lesz.",
                "2" => "Az őszi gyűlés pénteken lesz.",
                "4" => "<script>alert('próba')</script> Az őszi gyűlés.",
                "5" => throw new InvalidDataException("A megbeszélés átirata még készül."),
                _ => throw new HttpRequestException("Hiányzó eredmény.", null, HttpStatusCode.NotFound)
            };
            return new(item.Title, item.Time, text);
        }
        var path = "/api/meetings/" + Uri.EscapeDataString(item.Id);
        var status = await client.GetFromJsonAsync<MeetingStatus>(path)
            ?? throw new InvalidDataException();
        if (status.Status is "queued" or "running")
            throw new InvalidDataException("A megbeszélés átirata még készül.");
        if (status.Status != "completed")
            throw new InvalidDataException("A feldolgozásból nem készült eredmény.");
        var transcript = await client.GetStringAsync(path + "/transcript");
        if (string.IsNullOrWhiteSpace(transcript))
            throw new InvalidDataException("Az átirat üres.");
        return new(item.Title, status.StartedAt, transcript);
    }

    public void Dispose() => client.Dispose();
    private record Csrf(string CsrfToken);
    private record MeetingStatus(string Status, [property: JsonPropertyName("started_at")] string StartedAt);
}
