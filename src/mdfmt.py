"""Markdown helper: keeps bullets together and puts every other line in its own paragraph."""


def md_lines(lines: list[str]) -> str:
    out: list[str] = []
    previous_bullet = False
    in_fence = False
    for raw in lines:
        for line in str(raw).split("\n"):
            if in_fence:
                out.append(line)
                in_fence = not line.strip().startswith("```")
                continue
            if not line.strip():
                continue
            bullet = line.lstrip().startswith("- ")
            if out and not (bullet and previous_bullet):
                out.append("")
            out.append(line)
            previous_bullet = bullet
            in_fence = line.strip().startswith("```")
    return "\n".join(out)


def schedule_markdown(text: str) -> str:
    """Turn the plain-text schedule (indented lines) into markdown bullets that survive being re-rendered later."""
    lines = []
    for line in text.split("\n"):
        lines.append("- " + line.strip() if line.startswith("  ") and line.strip() else line)
    return md_lines(lines)
