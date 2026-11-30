using BlazorW04.Components;
using BlazorW04.Services;

var builder = WebApplication.CreateBuilder(args);
builder.WebHost.UseUrls(builder.Configuration["urls"] ?? "http://127.0.0.1:3000");
builder.WebHost.UseStaticWebAssets();
builder.Configuration["AllowedHosts"] = "127.0.0.1;localhost";
builder.Services.AddRazorComponents().AddInteractiveServerComponents();
// A bejelentkezési cookie minden Blazor-munkamenetnél külön tárolódik.
builder.Services.AddScoped<MeetingService>();
var app = builder.Build();
app.UseAntiforgery();
app.MapStaticAssets();
app.MapRazorComponents<App>().AddInteractiveServerRenderMode();
app.Run();
