namespace MeetingNotesAPI.Models;
public sealed class MeetingOptions
{
    public OmegaAiOptions OmegaAi { get; set; } = new();
    public int MaxUploadMb { get; set; } = 100;
    public bool EnableSwagger { get; set; } = true;
}
public sealed class OmegaAiOptions
{
    public string BaseUrl { get; set; } = "http://127.0.0.1:8768";
    public string ApiKey { get; set; } = "";
}
/// <summary>Az OmegaAI felé átadott, hitelesített belső felhasználói kontextus.</summary>
public sealed class ClientOptions
{
    public string Name { get; set; } = "";
    public string OwnerId { get; set; } = "";
}
