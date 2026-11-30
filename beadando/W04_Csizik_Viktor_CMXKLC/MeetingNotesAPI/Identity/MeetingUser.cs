using Microsoft.AspNetCore.Identity;
namespace MeetingNotesAPI.Identity;
/// <summary>SQLite-alapú felhasználó, Microsoft Identity jelszóhash-sel.</summary>
public sealed class MeetingUser : IdentityUser
{
    public string FullName { get; set; } = "";
}
