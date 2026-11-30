using System.Text.RegularExpressions;

namespace BlazorW04.Services;

public record ComparedWord(string Text, bool Different);

public static class TextComparison
{
    // A szavak kis- és nagybetűtől független előfordulását hasonlítjuk össze.
    // Az ismétlések számát is figyelembe vesszük, a sorrendet nem.
    public static List<ComparedWord> Compare(string text, string other)
    {
        var counts = Regex.Matches(other, @"[\p{L}\p{N}]+")
            .Select(match => match.Value)
            .GroupBy(word => word, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(group => group.Key, group => group.Count(), StringComparer.OrdinalIgnoreCase);
        var result = new List<ComparedWord>();
        foreach (Match token in Regex.Matches(text, @"[\p{L}\p{N}]+|[^\p{L}\p{N}]+"))
        {
            var different = false;
            if (char.IsLetterOrDigit(token.Value[0]))
            {
                counts.TryGetValue(token.Value, out var remaining);
                different = remaining == 0;
                if (remaining > 0)
                    counts[token.Value] = remaining - 1;
            }
            result.Add(new(token.Value, different));
        }
        return result;
    }
}
