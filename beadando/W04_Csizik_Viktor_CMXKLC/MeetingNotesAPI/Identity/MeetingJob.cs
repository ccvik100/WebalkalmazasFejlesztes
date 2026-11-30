using System.ComponentModel.DataAnnotations;
namespace MeetingNotesAPI.Identity;
public sealed class MeetingJob
{
    [Key] [MaxLength(32)] public string Id { get; set; } = "";
    [Required] [MaxLength(450)] public string OwnerId { get; set; } = "";
    [MaxLength(150)] public string Title { get; set; } = "";
    public DateTime CreatedAtUtc { get; set; } = DateTime.UtcNow;
}
