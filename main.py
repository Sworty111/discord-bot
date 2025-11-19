import discord
from discord.ext import commands
from discord import ui, app_commands
import os
import asyncpg

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

ROLE_ID = 1412186494465998956


# =====================================================
#            ПІДКЛЮЧЕННЯ ДО POSTGRES
# =====================================================
DATABASE_URL = os.getenv("DATABASE_URL")

async def init_db():
    bot.db = await asyncpg.create_pool(DATABASE_URL)

    # Таблиця для зберігання звітів
    await bot.db.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id SERIAL PRIMARY KEY,
            user_id BIGINT,
            target_id BIGINT,
            purpose TEXT,
            items TEXT,
            count TEXT,
            report_type TEXT,
            created_at TIMESTAMP DEFAULT NOW()
        );
    """)


# =====================================================
#                ТИП ЗВІТУ
# =====================================================
class ReportTypeSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="🎁 Видача", description="Видати предмети іншому учаснику"),
            discord.SelectOption(label="👤 Для себе", description="Отримання предметів для себе"),
            discord.SelectOption(label="📦 Поповнення складу", description="Додати предмети на склад"),
        ]

        super().__init__(
            placeholder="Оберіть тип звіту...",
            options=options,
            min_values=1,
            max_values=1
        )

    async def callback(self, interaction: discord.Interaction):
        report_type = self.values[0]

        if report_type in ["👤 Для себе", "📦 Поповнення складу"]:
            await interaction.response.send_modal(
                ReportPurposeModal(report_type, interaction.user)
            )
            return

        role = interaction.guild.get_role(1412186494465998956)

        embed = discord.Embed(
            title="👥 Оберіть учасника",
            description="Виберіть кому видається:",
            color=0x2b2d31
        )

        view = MemberByRoleView(report_type, role)

        await interaction.response.edit_message(embed=embed, view=view)


class ReportTypeView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(ReportTypeSelect())


# =====================================================
#        ВИБІР УЧАСНИКА (ЛИШЕ ДЛЯ ВИДАЧІ)
# =====================================================
class MemberByRoleSelect(discord.ui.Select):
    def __init__(self, report_type, role):
        self.report_type = report_type

        options = [
            discord.SelectOption(label=member.display_name, value=str(member.id))
            for member in role.members
        ]

        super().__init__(
            placeholder="Оберіть учасника...",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(self, interaction: discord.Interaction):
        member_id = int(self.values[0])
        member = interaction.guild.get_member(member_id)

        await interaction.response.send_modal(ReportPurposeModal(self.report_type, member))


class MemberByRoleView(discord.ui.View):
    def __init__(self, report_type, role):
        super().__init__(timeout=None)
        self.add_item(MemberByRoleSelect(report_type, role))


# =====================================================
#                          МЕТА
# =====================================================
class ReportPurposeModal(ui.Modal, title="📝 Звіт складу"):
    def __init__(self, report_type, member):
        super().__init__()
        self.report_type = report_type
        self.member = member

        self.purpose = ui.TextInput(
            label="Мета:",
            placeholder="для чого видається / береться / додається",
            required=True
        )
        self.add_item(self.purpose)

    async def on_submit(self, interaction: discord.Interaction):

        embed = discord.Embed(
            title="📌 Оберіть предмети",
            description="Виберіть необхідні предмети:",
            color=0x2b2d31
        )

        view = ItemSelectView(self.member, str(self.purpose), self.report_type)

        await interaction.response.edit_message(embed=embed, view=view)


# =====================================================
#                    СПИСОК ПРЕДМЕТІВ
# =====================================================
ITEMS = [
    "Одяг",
    "Аптечки",
    "Зброя",
    "Гроші",
    "9х19",
    "5.56х45",
    ".45acp",
    "7.62x39",
    "12/70",
    ".338 lupa magnum",
]


class ItemSelect(discord.ui.Select):
    def __init__(self, member, purpose, report_type):
        self.member = member
        self.purpose = purpose
        self.report_type = report_type

        options = [
            discord.SelectOption(label=item, emoji="📦")
            for item in ITEMS
        ]

        super().__init__(
            placeholder="📦 Оберіть предмети...",
            min_values=1,
            max_values=len(ITEMS),
            options=options
        )

    async def callback(self, interaction: discord.Interaction):
        selected_items = self.values

        embed = discord.Embed(
            title="🔢 Вкажіть кількість",
            description="Натисніть кнопку, щоб вказати кількість.\n\n" +
                        "\n".join(f"• {i}" for i in selected_items),
            color=0x2b2d31
        )

        view = CountButtonView(self.member, self.purpose, selected_items, self.report_type)

        await interaction.response.edit_message(embed=embed, view=view)


class ItemSelectView(discord.ui.View):
    def __init__(self, member, purpose, report_type):
        super().__init__(timeout=None)
        self.add_item(ItemSelect(member, purpose, report_type))


# =====================================================
#                     КІЛЬКІСТЬ
# =====================================================
class CountButtonView(discord.ui.View):
    def __init__(self, member, purpose, items, report_type):
        super().__init__(timeout=None)
        self.member = member
        self.purpose = purpose
        self.items = items
        self.report_type = report_type

    @discord.ui.button(label="Вказати кількість", style=discord.ButtonStyle.primary, emoji="🔢")
    async def enter_count(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(CountModal(self.member, self.purpose, self.items, self.report_type))


class CountModal(ui.Modal, title="Кількість предметів"):
    def __init__(self, member, purpose, items, report_type):
        super().__init__()
        self.member = member
        self.purpose = purpose
        self.items = items
        self.report_type = report_type

        self.count = ui.TextInput(
            label="Кількість:",
            placeholder="Наприклад: 3",
            required=True
        )
        self.add_item(self.count)

    async def on_submit(self, interaction: discord.Interaction):

        # 🟢 зберігаємо в базу
        await bot.db.execute("""
            INSERT INTO reports (user_id, target_id, purpose, items, count, report_type)
            VALUES ($1, $2, $3, $4, $5, $6)
        """,
            interaction.user.id,
            self.member.id,
            self.purpose,
            ",".join(self.items),
            str(self.count),
            self.report_type
        )

        embed = discord.Embed(
            title="📋 Звіт складу",
            color=0x2b2d31
        )

        embed.add_field(name="Хто бере:", value=f"{self.member.mention}", inline=False)
        embed.add_field(name="Що бере:", value="\n".join(f"{i} ({self.count})" for i in self.items), inline=False)
        embed.add_field(name="Мета:", value=self.purpose, inline=False)

        embed.add_field(
            name="📸 Скріншот:",
            value="На фото має бути видно інвентар до та після.",
            inline=False
        )

        embed.set_footer(text=f"Дата: {interaction.created_at.strftime('%d.%m.%Y %H:%M')} • Автор: {interaction.user.display_name}")

        report_msg = await interaction.channel.send(embed=embed)
        thread = await report_msg.create_thread(name=f"Скріншоти – {self.member.display_name}")

        await interaction.response.send_message(
            f"Готово! Скріншоти сюди: {thread.mention}",
            ephemeral=True
        )


# =====================================================
#                /звіт
# =====================================================
@bot.tree.command(name="звіт", description="Створити звіт складу")
async def zvit(interaction: discord.Interaction):
    embed = discord.Embed(
        title="Оберіть тип звіту",
        description="Який звіт потрібно створити?",
        color=0x2b2d31
    )

    await interaction.response.send_message(
        embed=embed,
        view=ReportTypeView(),
        ephemeral=True
    )


@bot.event
async def on_ready():
    await bot.tree.sync()
    print(f"Bot logged in as {bot.user}")


async def main():
    await init_db()
    await bot.start(os.getenv(""))


import asyncio
asyncio.run(main())
