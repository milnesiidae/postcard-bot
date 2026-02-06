import asyncio
import os
import textwrap
from datetime import datetime
from io import BytesIO

import discord
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageText

intents = discord.Intents.default()
intents.message_content = True

client = discord.Client(intents=intents)


@client.event
async def on_ready():
    print(f"We have logged in as {client.user}")


async def _attachment_to_image(at: discord.Attachment) -> Image.Image:
    buf = await at.read()
    return Image.open(BytesIO(buf))


async def try_render_text(words: str, size: int) -> tuple[ImageText.Text, int] | None:
    font = ImageFont.truetype("GoogleSans-SemiBold.ttf", size)
    text = ImageText.Text(words, font)
    _, _, right, _ = text.get_bbox()
    # Check if this is too wide.
    if right <= 1762:
        # It fits, return it.
        return text, right
    # Try to word wrap.
    pixels_per_char = right / len(words)
    chars_per_line = 1762 / pixels_per_char
    wrapped_words = "\n".join(textwrap.wrap(words, width=chars_per_line))
    text = ImageText.Text(wrapped_words, font)
    _, _, right, bottom = text.get_bbox()
    if right < 1762 and bottom < 431:
        return text, right
    # Didn't fit, try another font size somewhere else.
    return None


async def render_text(words) -> tuple[ImageText.Text, int] | None:
    for size in range(96, 23, -1):
        val = await try_render_text(words, size)
        if val is not None:
            return val
    return None


async def render_front(message: discord.Message) -> BytesIO:
    at_imgs = await asyncio.gather(
        *[_attachment_to_image(at) for at in message.attachments]
    )

    img = Image.new("RGB", (1875, 1275), (255, 255, 255))
    if len(at_imgs) == 1:
        # Single landscape image, full bleed.
        at_img = at_imgs[0]

        if at_img.height > at_img.width:
            # This is portrait so rotate 90 degrees to fit better.
            at_img = at_img.transpose(Image.Transpose.ROTATE_90)

        at_img = ImageOps.fit(at_img, img.size)
        img.paste(at_img, (0, 0))

    elif len(at_imgs) == 2:
        # 2 portrait images with 0.125" gutter between and rounded corners.

        # Make sure everything is portrait.
        at_imgs = [
            (
                at_img.transpose(Image.Transpose.ROTATE_90)
                if at_img.height < at_img.width
                else at_img
            )
            for at_img in at_imgs
        ]

        # Fit all images.
        at_imgs = [ImageOps.fit(at_img, (844, 1125)) for at_img in at_imgs]

        # Create a mask.
        mask = Image.new("L", at_imgs[0].size)
        draw = ImageDraw.Draw(mask)
        draw.rounded_rectangle((0, 0, mask.width, mask.height), 37.5, (255,))

        # Draw both images into place.
        img.paste(at_imgs[0], (75, 75), mask=mask)
        img.paste(at_imgs[1], (956, 75), mask=mask)

    elif len(at_imgs) == 4:
        # 4 landscape images with 0.125" gutter between and rounded corners.

        # Make sure everything is landscape.
        at_imgs = [
            (
                at_img.transpose(Image.Transpose.ROTATE_90)
                if at_img.height > at_img.width
                else at_img
            )
            for at_img in at_imgs
        ]

        # Fit all images.
        at_imgs = [ImageOps.fit(at_img, (844, 544)) for at_img in at_imgs]

        # Create a mask.
        mask = Image.new("L", at_imgs[0].size)
        draw = ImageDraw.Draw(mask)
        draw.rounded_rectangle((0, 0, mask.width, mask.height), 37.5, (255,))

        # Draw all 4 images into place.
        img.paste(at_imgs[0], (75, 75), mask=mask)
        img.paste(at_imgs[1], (956, 75), mask=mask)
        img.paste(at_imgs[2], (75, 656), mask=mask)
        img.paste(at_imgs[3], (956, 656), mask=mask)

    out_buf = BytesIO()
    img.save(out_buf, "PNG")
    out_buf.seek(0, 0)
    return out_buf


async def render_back(message: discord.Message) -> BytesIO | None:
    img = Image.new("RGB", (1875, 1275), (255, 255, 255))

    val = await render_text(message.content.strip())
    if val is None:
        return None
    text, text_width = val
    d = ImageDraw.Draw(img)
    d.text(((img.width - text_width) // 2, 57), text, "#000")

    out_buf = BytesIO()
    img.save(out_buf, "PNG")
    out_buf.seek(0, 0)
    return out_buf


@client.event
async def on_message(message: discord.Message):
    if message.channel.id != 1466629392909209794:
        return

    if message.author == client.user:
        return

    if message.thread is None:
        for i, at in enumerate(message.attachments):
            if at.content_type not in {"image/jpeg", "image/png", "image/heic"}:
                await message.channel.send(
                    f"Attachment {i}: Unsupported attachment type {at.content_type}"
                )
                return
            if at.flags.animated:
                await message.channel.send(
                    f"Attachment {i}: Cowardly refusing to create animated postcard"
                )
                return
            if at.width < 400 or at.height < 600:
                await message.channel.send(
                    f"Attachment {i}: Image resolution too low ({at.width}x{at.height})"
                )
                return
        if len(message.attachments) not in {1, 2, 4}:
            await message.channel.send(
                f"Must send 1, 2, or 4 images (got {len(message.attachments)})"
            )
            return

        thread = await message.channel.create_thread(
            name=f"Postcard {datetime.now().isoformat()}",
            message=message,
            reason="Starting postcard creation",
        )
        front_buf = await render_front(message)
        back_buf = await render_back(message)
        if back_buf is None:
            await thread.send("Sorry that text won't fit")
        else:
            await thread.send(
                "How does this look?",
                files=[
                    discord.File(front_buf, "front_proof.png"),
                    discord.File(back_buf, "back_proof.png"),
                ],
            )


if __name__ == "__main__":
    client.run(os.environ["DISCORD_BOT_TOKEN"])
