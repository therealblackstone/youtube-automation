from pathlib import Path

def create_video_brief(topic):
    folder = Path("scripts")
    folder.mkdir(exist_ok=True)

    content = f"""
YOUTUBE VIDEO PROJECT
Topic: {topic}

Next steps:
1. Research reliable information.
2. Write the video script.
3. Generate narration.
4. Prepare visuals and captions.
5. Render the video.
6. Ask for owner approval.
7. Upload only after approval.
"""

    output = folder / "video_brief.txt"
    output.write_text(content.strip(), encoding="utf-8")

    print(f"Video brief created: {output}")

if __name__ == "__main__":
    topic = input("Enter your video topic: ").strip()

    if topic:
        create_video_brief(topic)
    else:
        print("Please enter a topic.")
