import asyncio
import base64
import colorsys
import functools
import importlib.util
import io
import logging
import math
import os
import random
import re
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from datetime import timezone as dt_timezone
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands, tasks
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import Coalesce
from django.db.models.signals import post_save
from django.utils import timezone
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from bd_models.models import BallInstance, Player
from catchcoins.models import Auction, AuctionSettings, Bounty, BountyListing, Club, ClubOwnership, ClubPass, ClubPassTier, LeagueLogo, RedCardPrize, RedCardSettings, ShopItem, SpecialEvents, SpotlightClub
from settings.models import settings

CATCH_REWARD = 5  # coins for catching a ball

DAILY_MIN = 250  # /earncoins daily pays a random amount between these, plus the streak bonus
DAILY_MAX = 500
DAILY_COOLDOWN = timedelta(hours=24)
STREAK_GRACE = timedelta(hours=48)  # claim within this long to keep your streak
STREAK_DAY_BONUS = 2  # extra coins for every day of streak
WEEK_BONUS = 50  # extra bonus added for every 7 days of streak
STREAK_BONUS_CAP = 1000  # the streak bonus never goes above this (so a daily claim is at most DAILY_MAX + this)


def streak_bonus(streak: int) -> int:
    """The extra coins of /earncoins daily: 2 for every day of the streak and 50 for every 7 days, at most STREAK_BONUS_CAP."""
    return min(STREAK_BONUS_CAP, STREAK_DAY_BONUS * streak + WEEK_BONUS * (streak // 7))


DAILY_KEY = "catchcoins_last_daily"
WEEKLY_KEY = "catchcoins_last_weekly"
WEEKLY_MIN = 1000  # /earncoins weekly pays a random amount between these
WEEKLY_MAX = 2000
WEEKLY_COOLDOWN = timedelta(days=7)  # counted from your last claim
STREAK_KEY = "catchcoins_daily_streak"

GUESS_REWARD = 3  # a normal club
LEGACY_REWARD = 25  # added when the club is legacy
FEATURED_REWARD = 100  # added when the club is featured
SECRET_REWARD = 50  # added when the club is secret (a plain secret club in /guess club pays this instead of the 3)
SHINY_REWARD = 15  # added when the club is shiny 💎
PRISMATIC_REWARD = 100  # added when the club is prismatic 🌈
COSMIC_REWARD = 250  # added when the club is cosmic 🌌
TIER_ICON_DATA = {  # tiny PNGs of the tier emoji (💎 🌈 🌌 🌑 🔮), because the picture drawer has no emoji font
    "supernova": "iVBORw0KGgoAAAANSUhEUgAAABwAAAAcCAYAAAByDd+UAAAIG0lEQVR42o2Wa4xdVRXHf/tx7rmvmem8ZzqdUmwpZAbqgBAJEtuxisQ2PDQzoIZEjYmPiCgfDH7A22sAo6gxkcRQjKAoyr0fNAFRAWkbFAFbKKVDSu0U+prpvOfeuefee+45e28/TNsAbcWV7LPPh3PWL2vttdf6C85jhZGCGi2OGoDHHntpsHYydWulHF0XBuZihddijGPehOVGSh5o707+7cIN+vHPbR4cAygUCmp0dPnf95o4J6zg1OioMI/84tm+eLZ92+LJ+LNRoDPGxMQmwpgYEDglmUNS9TxaOkXQvz77+9aBmdyXr7124rSP9wWe/vDBHzzzcTPX/lsVZ7pbeg2JpDCH9i2KejUWUkvhBDjAgT0YhK4aozq7OrlgKHmyqa922zdv2vDsuaDiXGl86L6/f6ox1fanppakt/HWnri9N60SvhKv7Zrmr786RCKtsA6sECDgrTBiyVoX12PjpzL6ss19kd9WuvnOz2z480ihoIrvSK88/ZLLOTlavMVs//5fBqOpFYWWZt/b+tXVpq0zpYP5UATzIWEpwnOgWV6+BIOjXIv5wOqsuOrqHl1eXDIHX57ypO14/P5HXxwo3nKLyeWcPAt4GtpYaNnu2VTmoyM9MaFTSxM1qFvK4xWqry+Q9kBbh3cqPTPGUK1GDH2wjeGP9RA7oepLlXhumoyX6X4I59Q7GfL0ueXzwvZEO2/UYdM164Y8k5JSl48FRKUGU6/Mc+yZSagbhJZ4gHSOY/WIxWpEd2eSqz/SxYYNbaxb2wRK6/mFuVjItmt+9Ie9N+XzwhYKy2AJMDKGA7BV72vNWc/19mdYOBpQnQ058Y9pZl6eIwotJxZClIUIONyIKNUiLlrXQu7eK+ldmQEc9973ITZvWY2JjAgqkfPT7V8BGBtZZqhcLieH88P2nm892pt1Xff3dPqJbEaK2kJDzO9doDZZw0spJhZCKnWDkILxsEHgwJOCej1meiok1eQRBIZnnp/m0JGAWsOIhC9F84pkz/qBzQ//cONFS7lcTurBNwYFQCLuGGxuasoIjA1m6rJ6JKAxU8dLK6YXG5SrMb6WHI9jAufQQqC0oC3rceKtMntfTpBpTbJ7zxwqpVm7OiucL20ync0ke1ovAyYHB7cJPTbQKQCUTPQr5VEPanahUpPxTEhCCqp1SykwaCUQzhEYiwKwjnRS40mBVYITRwOYaSxHHVo+/YkeXjxQt6VIykwq3Qcw1omQm9gEQDLdlJJKUQ8igoUIA1jnCGoG4RzSLR+4QiAcKAcmtpjI4hzU6jGlxTqZtGb0hlWsXZNl4+VZets8VLotdaZKd7ITgFIwX4oxGCewApwSy5f7NMw5hIMerZYrTUKlEtG7tpmO7jRRw5JKKAZWNbGqa9m/1orYGkrzU+UzwME3ZhyAc+bt0DYwCmWlwEqJlYKEkjgHWLAWVgjBoOexwlPUI8clV3TQ1ZehHlp8X0Hs2LFzlumZkKd3l9ThqRpJ7d4GGJwpOjlSHLEAR6Ze318ztRnpJ0WkhYs9SUNLdFKRSSkQ4JzDOEh7kjVCc8WFLaxoS9Da4RPHlplyg6PlEJ1U/Gtf2dVdQmAqs5OTh18HGB0ZsVIgXKHg1PbiXaWI6GmdyWCUMrGniBOKyJMksh7ZFh8/4yGTilAIWtc3M3xjP7YU0dSkGf5kH5mE5MRiyFSlwcRcbJyfJo4bT2+/a7RUKDiFEKd6XLEIQDkuP1B1dWxSi8iTNBKKyNeEnsIlNclmn0xrknRrknIp5s39JUqzDYKJkPGDZSpBjBaCpYbBJLQIoyqV0swDAEWK754WhRGnRovC/OTul36zsu2C24K5mUgZPGEs0jkkIMXyQ2hJGDvKlQYd65oIQ8f4RIU5Y/HbkmS709GaS9d6E5P/+fX3bl3/hZGCU8VTY+pM8x4b2OZyOScPje+5Y7Y++6bf3uZFPnGcVET+8gpP7Q1P4po9ZHOCuYWIpdCSXeHjpxReRpqeC/u8hcXJNw/sffbbOefkwNg2d5pzppPv2rXLbdqE+PED36ldfNnHnsq0tG5NNbV3RKZu0VIYT2G1xHgK42tCIHJglARPsmQNJq1s/+BaFdmlw+Pje65/+O7PT25im8jnh+15J34u52Q+L+zttz+66tL1Q0XrdX04DAKXlLHEOZyF2Dji2C7nWAtiJZnTnu1a0y38+Pi+F157aevv8rcdzzkn80LY99U0O3I79HB+OH7wS9c8cd0N39j676Uhc6LaosJIYGMDWIQUGK1wCY2XllzQsmSvkrvlC3/8+d4vbn/+8tg5Kd4DO0+EyHwe+8jt16/14uhAUht15dClIm4eYEH1UxIdBKRBQFrXaRXzdJgjMLOfV17db5WfksdL9c1f/+WO5wojI2q0WHyXptFnx7dRwi57bGL2+g2rO7R1XvzP3W/ovvZxmjNJ2qVHt+cjBERhSCWo8kqpykI1piWbtiYyYn5haRh4bmx6+qyAzgIODnY5gNZscnO5HprYOJtKaN6aDkl4EThYqoVY64jMsnJL+xrf05yYrbhsStsVmeTlAINdXe59gafuJyfna6+2Z/ybUU5NLVatlpLFwIrmdEI0Z3ycdVgHQT12i5W68z2JlNITDmYWay+eT2Cfs2hyIPPgvrtl6M6VbZk7hBD9CSXRWhLFFpbVIdY6PC1JJjRBPWKxEh4v1+Kf3fPEnp/mQOTB/l/Ad9rmS1a2X7u+d4sQbFFKDEkh+pOeTnmexFlXt84drTbMa0E1fmrfVOXJJ/ccnP1f/v4LrxMGEsA+9pEAAAAASUVORK5CYII=",
    "eclipse": "iVBORw0KGgoAAAANSUhEUgAAABwAAAAcCAYAAAByDd+UAAAFx0lEQVR42p2WS4xcVxGGv6pz7u3nPJzxgIhjhUdAygqhhESYx4AdI2BhkKJGrFiBQAJWsENo5C0S4iUh1ixgYQkRCdkEByt+JIRYliVAk01kMdiAE2diz6N7uvueU8Xiztvj2FBSb+7te/76q/76Twn7Ra8XOHUqA0x9eG56sts4IVX1+ZxGTwocjs12QxtNLOU1sGtWVS+J6u8XX37heSCDC4gAtvdouRfYzJETE21b+05Q+Vpodd/n1Zg8HOBuSCgIzTYiCiKkwQqeE6HZvZIs/+z6S3/81d7E9wecm4ucP58OP/Gp4xL4hcbyMUSQWJpVI8ddJUTRogQHcPJ4aICLqIZGU0QDeTR8sVq7/fUbV195fS9ouAvsyDPfJI1+o6GY0bKZBKRau6O23tdcDcWGfXAnNFuk1Tvk/qrYeKS4ixaluVsOjeb7pWh+pTv77ldXzp75B71eYGHBtwF7vcDp0/nQRz7+jSDySylK95w89ZdDHg4EM9CASF2Q0OwgsaDqL2/USbA0BhBtNDWPRklVJ0LZ+nL7Xe85t3r29HWYVzjvskn50BNHPkPKf9IQrZiY1tHbbwiyo+LuAMTOJKHVASAPB+TBKr7xrkYMuGXcLZfd6SBl8z9p5faT108cv8nJuoc6OzfXbqymv3saPxpaHQPRvL66o8WOaCB2ptCysQWOCJjhQOovY6Ph9nPAc06t2YdjSum5xUt/+BK9XgiAz8y+97sq/qylKnlKwasRO9mJKMXUQWqx+G5Vq4I7eb1fT8HOqggK5LI79Xjr4OyF1bNnruljT31uEuxbNh67iCruuz8C3B3P6W6wzffVGE8VoLtnTgN5vU8erHpRtr4HoOOQvijCIfPsgIZWFwkR3HG3GsSdPBrsN7XgIDFuMM1bSRXdacqpGUQ1jJffljwcHH34E8c+FDWGL1jlXn/q9aFuSAgU7QksVaTBKvujbfQ3RIrJh7DxsGaqSmi2ccugAc/ZBG8WJsdUJHwUUcFdQciDNSxXaKNF7ExuuUlotrlnuKNFSexOUUwcwHPCqhEiSiib4OaIgOgRReSR0OqgRUM2FSai2HjEeHmJPBzQmJrdXzB7QLHaOj0lUn8FxwntLqHVFRw0xg+oiDREI+X0wa3egeCpIg3WcHzbBUW4b6jWcyqyPbutLrgjaDtu9sGrVCtx89ANprgzXllCyyaxPYGEcF+msTO5/R/fOCtG3A21nPuiobYmt7sluBE2GjBeXqpFcT+muxJyRISiO41ZXlbwa3UGhYFsjcFdLETBEmm9z/8RjuDivqDu9rIAGguPnUlEFYkFxeRDaNHYAyx4zu9c0v1CRNxMPNtFTcPhc26Zeug7lNOzlFMzhEYLjXH3pe1eP3sQ8WwmaOZuppbzbVaWz+m/vP9CTuO/aohglreM1zLaaCOhqOXuhsSiVqA/MDHS+lomV7jbbxcXLt9UrlyprBr9EBFxkV1HSQgUkzPEiWmKiQO1VYXIgyI67gKCxuSj/o9qJczP6z9fefHX1XBwKcQiAmnLxtwRVUKzgzZau2brPtRwM6r+SmocmA1m+ceLf7nwGr2ebtm7jwdfzSm9hVv0XNWl3fz5/ygUM8Z3lqoQYlGN1v+8+Ma1H2xc9CY7t6vDTx39ZCjimTwadGJrIrlbxAxtNPeZr3vS81wNk7gXUhSvrd166+ithcs3N+4uqxmeOpXp9cL1V89dNKs+q2XrhhZFxD1Xq7dztbzkntI73Bhb6SRAys5koWXj0uram8duLVy+yfy8bspd9ttJDz0190ij2fmJlo1nPSdGt98ktLoWGq1aB7LLiBxBRIJqjORqXOVU/XTx0vPfB8abzO67CAMcfvro8Vg2vm3j9WOioRPb3c11dNvPEdwNy/kWln9XDQY/v3Hlwt82rXzv9n2vGinz83DypAE8+vQzj1Pop3E+Jho+qDE0cci5WhZjwS1fXBsunV+6evXfO5K2/ebnv8UxD6VXNAFzAAAAAElFTkSuQmCC",
    "cosmic": "iVBORw0KGgoAAAANSUhEUgAAABwAAAAcCAYAAAByDd+UAAAHqUlEQVR42rWWW2xcVxWGv7X3PufM3ZdxbMdpnDjOTWmMe0lApigNovShVUEFKh4KaoGqgJCKIhASEpUQj0j0pU+IhxaEUBGXipZCU0qEUFyRyElDk5jmNnHsxI49sWfGM57bOWdvHsZNL6SIF5a0tba0//X/Ovss/XtJz87v3uN53T9BXB5nwSHcIkQ5WD9yFj4M0wqFdihkUxZnBQSHKECWXbv8HeN5mWe1l73T2dZNwvezgLUQxoJWFmvB8wQcIO/ilQjNNmwZCtnYF3P8bIZE0MGDw+Fvj1X4rHGoHmfb1rmIWylaC4HnGMpHrNaTZNKK+aUIz0gHLoKsUyYCQyLQ4GJEwMaglCOOnevLe7g426MEIkDdrP7gckrSSSXdOSVKe2KMJ0oZUdrrLGVEa0/CUMmeHXlJZgbk1aO+7NuzJs8cuia1hsiWzTkZGR5UxvZGOr3h4LdFeb1g33dHIoLWitgadm2JKMwnKNeEegM8zyCiUEohohClQFnqawqfDCO35YnDHNOXulhtagJJo6VblnKtkvmPXybSIRGFQ8ikFJcXsvjaMdyvKa46lJKbWIBWGDHaP8Idm3fRk02xdzzDqZNltmyrM3w2ZLFU5WSuwpzXRr23O0QpRGmc04hoPKOptYSnH+7j5R8Oc/dIinpbEfgKz3S+0DrNp8bv5v7xfSSMx416jd/9bY61/CJf+vpFXG+DVuTwY9hUMuuColBKo1RHKJfzMJ4mtIrNfQH3jSXZORLwtYNddKcUlXpAtZmlGcHujVu5a3gXzdCxUA8p06Ts1zl+rclXftBPWM3RnU6wdcWn73qEzgzc95Q2iV4loJQR6xQTd2ZYLjnCSEglNHMlR14s33x+id7+Ddw9OsMd2wo0W92MD03gYsOWnjV2bS1y9LojbTR7zCBdzSzF5WXevj7LSqsm9VatpHODHUEBRCnRWjNzNcah0EpRaQgnCk3mKmmG+4e4Z+9uHr33OZ784s+xaxN0+Q9SaVQpUcZkypwoCnclhlCx5eXTU4TeKvlezeJyJCKuZHiny5xDKQ2iSHpCsy10ZTVdxrF702a+97kDbOhJYP0WfniQynyThyYe5LXpCifblxgZbfObM4JvNFkv4PClaXq7SqS8XipVRW8OxkZKGBGN0QrBYZ1GlFBvG7TAU1/u4qEHHaXzu3Fln8VqjWyPT7l2iKD1GMeuWKaK17j3EzUefyCm9Ms6F6cGqLki5+fL7N+VoFhusFwxZNIBpy70oDyjqDV8Kms+SguxNTx8oEgi0aTlQjbmcwRaEVrL7y/OUiis0dfXZLXt8ZeFc5Sp89K042eHLaawk+F2gj+/WeBjexqsNTXltTSZlCK2inrLoHJp+NETczz9+FWyKUUYx5wt9DOa38Hfjwww+dKdtCsDlKI6RmlSgWFtRbhYrPLafInR0Twn5mNe+O0gwdIQl25cpdyM2D7UZstgE+c0iEZrjac1ZmJslW88NgdRxIuTPXhs46HxOwjCfrI5S1cAzXbMXK1OWnnUVuFyuc0f5q7y6PgZ4ta/ONB7Dzv0MOeKc1xZvkE+q3nl2EaUglQyxrmOkSAKc7qQ5cVXhlgqhwxlR9i385P0pSIWl5qkrDBXFS5WKlyuL+PFHo224oXi20zWCkw+UmBbzvBXnuT1U0ucujqD0QaHkE46cGCdQsR2XEkE7fc/8tSZK4O9h49u5KsPfFp0DIXFFrEf8lZlhZ7uGTy/xh9nV+lLJvDTwk9n3sTEXaSre6kuTDBVUBw+c45WFGNUx0s6z6qsW6UgyoiL2yUztkMYGPTZmtjF6oJjplFixdQpVCvM2Qo/3tZkuWX4/smY3lYSrqfZnxhle62HQTXI6YUGv56cIibE1xrnHKJ8BAsuwr1jmyKgBPOPfzYYub6Jz3/kNk7WFrhiy6y4OiOjPsfOlznwJ2hhKVYV3RuFJ+6vMH2hm+nzPpNvzXJmfhYrEb5SWAlALERLoFKgujvCtoEgaFGYrkyS/Zt3MtW6xtH2DAaFwxHNWZ77QpZfHdNcm83xRD7Ntz67yvhHF8gO5Hjh9RyzlQVia/G0xkkCaV9CqoehfQVUCuePQHI/LtgJygAWs2/rHoY2ZVhYLHHQjJAniUYRNoULR0ImtEczp7g83+CNKcPmrYbpQovrjXmiGIzxcGik+gpUjwARSAB2FalPQeMUJMaQ7s8gKouJ4haRqTIY5yiuNplavYp1MdY1aRcsFhjqtyRTjheP+rw65XFhNiKTAK0DnIuQ0i+gMQUqA3h0HnMDyuu0T+MEEs2AN44prbV4481lymvTlErH0a6BC26HYDvK+NgoZEM+4NqSUCyWiMImiWQ3oetCKMHy89A6ByoHxLDeJp28vlcZsHVk7YgzK+XTuOgsYfUESQk7gPYUrjmMS30cnRzj+InLmNYkfnwJz7WxtSwS7Ib2LLQLoLLrYh8WFtAgKWRs7PbzRrsd4DvH+uyAA9fqZDOE2BWwdZwEnXnLReBCEA/EXyf8r+FEROI4vmCUMhrR1jn7/kIJOjlaxIkGSb97flPI/S9i771fbZxzNa2VimP3IeO0/54a+QAHtx6eb8GitSaO46qJougQ8Aww4Jzj/xEiQhzHi3EcH/o3i2tk7zzN2QUAAAAASUVORK5CYII=",
    "prismatic": "iVBORw0KGgoAAAANSUhEUgAAABwAAAAcCAYAAAByDd+UAAAGlUlEQVR42qWW249fVRXHP2vvfW6/38xv5jczbSltp60ClqmpxVrToFBJuSgYfJCJUd5MFF8U/wCTYRLiJaKYmJggGqMmRjs8mZgomhBi9EGDglDSlkxBA1Nop8Ncfpdz23v5cKaUcCmgJ9nJOTsn+5P1XXt91xL+j0dnseYRvGrzfXxmy8iRaT3UcuYTVjjcMryvDLrVOIlPrhY3HXps7Qn3v4COz2I/t4CXBTzAmdunbhw3cndq5ZbUmr3iBBQIEAdADEK1DeA9ARWEWcxF0Euf2vqFbiJfzRxHcAIVzSrxwSC4ICYLQbNgCbW+J6DOYWSewAL+uVsnb7oidfePpHI9ADkahgTSYMxkJYyV1nQqyDwkQSRVzH9490Cdxco8fm47ra8d2vLN8cTca6zAEB8EMd3SmG1Dy0TZQEwjJ/XmGgJFc9Y7AvUoThaon7hx4tqrx92vRlvmIDmBAmWqsGZ3H7ol2M3D80Z7EkE7EToaYboOEgXWLw/Uozh5nPrUsYmbd3fcr5PYTNKnJgmOfRuwfQgClJugRNArU/z2FjqZEjKHOiFODb4qLw98bBP23LHJz0x33PHYEYce3mwpHPvWoB0aUAWMWPx0m7BjBN+JEQPGK7EGpFaoBOvrt5dUZ7GyQH36polbp8fcQmxwYSjB7B5Yrl5vcjQEnOD3dwh7RvGtCOMDqa9RDwO1nA0JKyEiJ+KpIgdefjNw8zb6vxztfnB6PHokNkQhl2D29A3XbIAXyBXtRtQfniJMpFAF0qqiUMMp32KxznjFJ/SCo0aI1fBCbd8coTYZ4RcHtrUPdsJvkkhG6ePN9MC+BiuVcEWKP7wFH1miogaBE3WbJ8sRln2CIrQkZ8z0EcCaiFcZvIWks010y7f7B1ptN0OfmsnScc36Jdi2hPrIVgJCWtesEvH4cIwX6gzB0DF9HBVLYZqT1UEW/Qwr9S56xXPAly4BdRZrFvAnb+l+bDyzXyFXT6SWD6w1OSsVHXP4w5sw9byoKY8Ou2yEiExqMlln0e/jT+VdPFldT58pMApxDMRviHAGVWBHGn3bOmkK9Zqe0PFQCBjw103hE0tS15wNCb8bTFKqZdTk1Go4XnyZPxSfp6INcR/8GpN9w+R6G17xcvoi8KKT/Pu2iZtHEvNxcjyjtWXHADzgFT8zht+S4gpPD8cfh10KdXRMn+UwxcP5NzhdHYF4jahe47ozGQdebOv2NVePSWxeXt7WeuCNOew4ey8WDTmYnX2IFXLQjsNf1YFSsQJ/zTtcCAld0+ds2MGDg+9w3u+BZJm951LueKbDrhXr1TlLIrHJYHB+WAO4ORr3/9sN3V1tJ8coEZN5w5aiiS6Av3qMEFuSsuaMzzhVjTAqOWs6zg+G3+J82A3JKh9dHOXOf2VqEQ1jzg4Hg6Lq5392efR0XVbPALj7jmLmHyfsbLtPR6nJ6OO5orCkAYomunBlG1MFajH8oxxtki8VPxt+nXP1VZCscHhxlM/+M9MyEWpnTbF+4eFzF174/o9//pGTr1fRsbVpGy3HbYBiUKbypiI9hO0tQmJIqprnfcaST+maDf5e38BT1TEkXuXK5Yw7n061SowG8aG38tIXv/ujPb8EmJtTA5j5eTyIOlnAf2/nziwx5SFqhMQbRutGTgu6NWtaDXC6agFKjeP35V0IivHCHScyIjWhMMEsn3v+7h/+ZN/xhx7SaGkJPz8vgddO2Lw0t+4b7HHW7aACnaiNJKEx5cwQOhEuBPrqWPIpIzJk0c+wWB9Aoz7vP5uwd9l5Os72zy89eBF2zz1SvZVPG4AMs9c5IwSCvK6BasuhscWqciE4esGRSMkz9SFUW0DgQy9GGllne4PByoVzT98/N6dmaek+/3ZdyABsTcwOLCAEks1/A2g7Qq0gKOd9TECpiTjjrwXjSQvL7hXnJRPqKv/tTxc+ubJ/PzI/Px8uC9wIvvvajtVLZp5dKtNVdRgCuWacD9vBVkz2LGO5pQKKqvcYqJw40TSAywLrQPvSziUgsUGAoNALFieegY7Q1w4Yz2TfEnuxRR0I5aunQPTZZxf0csDG2kTC5iSiWNXQvOGNoAqVCkUwiCq1OoIKqGcktwhK7aswPrH3VYCZmdl3Bo5Y1jAiCBFGMHEzp8SZgVTACC5Y4gCRGqhTiDJSE+NchLVe8nz9XY2bDmDDc9oN61dMZYJsSCU9SvpIteoJqx5TevK8ZMNbcs2RwTJEpVa9yPUGaatIpJdEo+W7Af4XkioYpj1+evMAAAAASUVORK5CYII=",
    "shiny": "iVBORw0KGgoAAAANSUhEUgAAABwAAAAcCAYAAAByDd+UAAAGYklEQVR42rWWa2xcRxXH/2dm7q7v+u06fqTOy0F2kxpRSt1EqaBYLUEgpRFpbERARUhRKoGEilBVRITX5lGh8BAfWkrT0CgBCbQVEVAgpSVsqEJJmjrBpDF209ixN36/99q763tn5vDh2mniNEBoONL9MjP3/M5jzjkD3EASCZZEhJsVZqZEguWN9tXyhTizaANARAYADnZcerhq1e0PBAFAFtdZwEIwAEhpeSKVepmIfgPA8KKediJ79XlaZp2gxQPPn7rw8duqqr6eX1zwEScKMP97z4gAPwd4s+nj40Mj33l0S/2fQg/iAu3t9jpgnFm0E9nvv3RuS21dzd5YYcknVQTIeNoCsP9lREV+kRJ+jjHvzf42zxt6cttdd55qjcdF+yKUACDBLFuIzF87zz8gV61/Ja2i5HvGMjODSN5kEo1hUE2lEvtPTNr9P/vz/eJgywmbSEi0tBjBzAQA8aeeKlhRs2b/+0qj5GR0EDAEiCTf5KWxgCxxlfjV6enguY4poWrX7V/Z/AMXzc0MMInjgGwhMtu2ffrJyrL8Wm/O6nWF0ilxAEGApCXDF7/lubsqL4aBPCVwamAOPzxx2ZE6o1FSsWG4/u5vg8gifjxU94czXfd/YGP9cTAMMQQR0XCO8eakRcwBXIcgxaIHi2CzzAACkKeABQ089vtL6B1NAwIMqaxylHDHLm/x9m09qb7S3OzesXbNMwVRgaFZQ4MLRL2ewXjAGBs3yM0ximKEYpdQEhModYE8RyDmEBzJcCXBVUCeAEoihDPTFjsbazCezuHc4CxdGE3TrJbkRQt+AnyokU6mxp93V5R/4Y3LgR3xITI6tDaigGyGMTJsroRLEGAtsKGG8Yk6B+XCARODFq+xBPC7IYPBLCPfEQAR0tkAvWOePTOmxVRq4Fn1zBl/U/laoMRhMAtEiEEUhisSJUQcwBggIgBfAxXFwIZVBpcXDNyogCskNBiKgLQGJhYYAkA2sAAYUUdiY00pf7hBYrgX98rOs+t+PVpQ8SnrFJWVxozJjylhLcNYQArAX2D4fuhBRAL3bTSIRQDfMuasRZlyIAhQAkhlGD0ew5Fhbi0IktmsLXdk0bzXc0/2woNSTB71uH5rcsgr/NzFEY5msz6XFjlU4Ia3JAjC0IKBTXUWK4oZgQYkEXy28JlRqhxIAjpnGaMLYYijEqiKwt5RHhH5Jjcz8M/uj+1s2tQvOc4q9726kZLGh/5uImW7BsY1X0jNk6+ZyoocFOZLTExZNKy2WL/SYiEI2xgDEESYsxqSCK5QeG3CgADUxAirY+CKfAlrA/N219sPfXnrXafjyaSixb6m0E66+onXdudV3/lckJvXgW9kSYGk+jUuGldHce96A21C2DWNBWGtxjiK7hlCZR7BEcwsyDhRqS719H1+z+baw8kkq6Ym0uG0aCeNOKvhdjpQvbdjdbRywzckzQQ5n51jZz28v0zg7qJCTGcYSlwPVASksoxqFxAANEgXFkpnoGewdc/m2sPPvsFO0z0ULJ8WhDhLtJNe2frmoUh57SOcmdKBJbWyWOKXj1QgKgmW+boZZRno9ix8C4BZF5cpNdg79tNdDZW7k8yqKRx1DIQGvWNsGwwSLIe+2bBbT6WS5JaqiGTdN6nxam8OsQhgbPgnL9aeIGAmYORMCCsqU2okNf3yrobKRxPM8qPAFdhyIEDEON/GIArSqVd3am+sR0QLFdiaF7sy0PbaHC4V/HQAwFpTUKTU5Ih3ruv1k83MbM+3tTER8Q0H8BVpTki80GLKv3Skzq1pPCGc2AqrM/bQZyvFxgoH2YAhKPRuXgM9s9q6MUfksrnhno7O+x7fvrnv6mF+zcB8V+ALLQbxpJp4esdberx7B7FemAscHO2a56h6p2kTgMmcYRmRCIKFbF/XWzse3765L8Es3w32nyWeVABQ87WTn7l93yR/8OnxoHtG21TGcv+85YuesX8cNcHRCc0H/nbxYQBIJlnhPUk8VLC2teOJ2/al+UBnxp/UzP1zhjtnjP9Kmvng6/2PAUCS3ytsGTT21bM/3n7E8pjPQf+cDk77zIf+MfqjWwsLK4YQvjWpqrX7xWOjzJPMfPj8+JGlMC49VW4hkylU+sWC7/5louf06Ny56j3xGDOLWw9bimycBQHY+/Nja771i5dWLa3h/ytXefM/ePYvptw9w/oAUcIAAAAASUVORK5CYII=",
}

ECLIPSE_REWARD = 500  # added when the club is eclipse 🌑
SUPERNOVA_REWARD = 2500  # added when the club is supernova 🔮
GUESS_TIME = 60  # seconds a single round stays open
TWIN_TIME = 90  # seconds a twin round (2 clubs) stays open
TWIN_CHANCE = 0.10  # chance that /guess club shows two clubs (0.10 = 10%)
TRIPLE_TIME = 120  # seconds a triple round (3 clubs) stays open
TRIPLE_CHANCE = 0.03  # chance that /guess club shows three clubs (0.03 = 3%)
GUESS_COOLDOWN = 0  # seconds before the same person can start another /guess club round (none)
LEGACY_SPAWN_CHANCE = 1 / 15  # the chance that a spawned club (/guess club, natural spawns, puzzles, blur, scouting...) is a legacy one
FEATURED_WEIGHT = 3.0  # featured clubs come up this many times as often as other clubs of the same kind (legacy or not)

# Chances that a spawned club is special. They are separate slices of one roll, so they never overlap.
SHINY_CHANCE = 1 / 30  # shiny 💎, about 1 in 30
PRISMATIC_CHANCE = 1 / 100  # prismatic 🌈, about 1 in 100
COSMIC_CHANCE = 1 / 150  # cosmic 🌌, about 1 in 150 (can't be crafted, only caught)
ECLIPSE_CHANCE = 1 / 500  # eclipse 🌑, about 1 in 500 (can't be crafted, only caught)
SUPERNOVA_CHANCE = 1 / 1000  # supernova 🔮, about 1 in 1000, the rarest (can't be crafted, only caught; never in packs)
SHINY_STRENGTH = 0.25  # how strongly shiny logos are tinted icy blue (0 = none, 1 = full)
SHINY_RAINBOW = 0.10  # the small rainbow hint left on shiny logos (0 = none)
PRISMATIC_STRENGTH = 0.30  # rainbow tint on prismatic logos
COSMIC_STRENGTH = 0.15  # violet/cyan tint on cosmic logos
RANKUP_COST = 5  # normal copies of a club needed to rank it up into a shiny
PRISMATIC_COST = 5  # shiny copies of a club needed to rank it up into a prismatic

PACK_PRICE = 500
PACK_SIZE = 5
LEGACY_PACK_CHANCE = LEGACY_SPAWN_CHANCE  # packs use the very same 1-in-15 legacy chance as spawns (change LEGACY_SPAWN_CHANCE to change both)
SECRET_CHANCE = 1 / 25  # the chance that a pick from a natural spawn or a guess game is a secret club (only when secret clubs exist)
DUPLICATE_REFUND = 0  # coins given back for each club in a pack that you already own

LEGACY_PACK_PRICE = 1000  # price of a legacy pack in /club shop (always gives one legacy club)

# Piece mode (/guess piece, the old hard mode): you only see 1 square of the logo (1 of the 16 puzzle squares). Nicknames count.
HARD_COMMAND = "piece"
HARD_TIME = 60  # seconds a piece round stays open
HARD_COOLDOWN = 30  # seconds before the same person can start another piece round
HARD_BASE_REWARD = 20  # a plain club pays this; legacy, featured and tier bonuses are added on top

# The three picture modes added to /guess. They always show a normal version of the club (like palette) and have a Hint button.
SILHOUETTE_COMMAND = "silhouette"
SILHOUETTE_TIME = 60
SILHOUETTE_COOLDOWN = 30
SILHOUETTE_BASE_REWARD = 10  # legacy and featured bonuses are added on top
SILHOUETTE_MAX_SOLIDITY = 0.93  # a logo whose outline fills more than this share of its convex hull is too plain (a bare shield or circle)
ZOOM_COMMAND = "zoom"
ZOOM_TIME = 60
ZOOM_COOLDOWN = 30
ZOOM_BASE_REWARD = 10
ZOOM_STEP_SECONDS = 12  # the picture zooms out this often
ZOOM_LEVELS = (7.0, 4.5, 3.0, 1.8, 1.0)  # how far in the picture starts, and each step after it (1.0 = the whole logo)
SCRAMBLE_COMMAND = "scramble"
SCRAMBLE_TIME = 60
SCRAMBLE_COOLDOWN = 30
SCRAMBLE_BASE_REWARD = 10
SCRAMBLE_GRID = 4  # the logo is cut into GRID x GRID tiles and shuffled

# Palette mode (/guess palette): the picture is a pie chart of the main colours of the logo. Normal or legacy clubs only (never a special version).
PALETTE_COMMAND = "palette"
PALETTE_TIME = 60  # seconds a palette round stays open
PALETTE_COOLDOWN = 30  # seconds before the same person can start another palette round
PALETTE_BASE_REWARD = 10  # a plain club pays this; the legacy and featured bonuses are added on top
PALETTE_MAX_COLOURS = 5  # slices in the pie
PALETTE_MIN_SHARE = 0.008  # a colour needs at least this share of the logo to be a slice
PALETTE_MIN_SLICE = 0.10  # every slice is at least this big, so small colours (a thin red line) still show

# Quick match (/club quickmatch): attack and defend with left, centre or right. Everything about a mode lives in QUICKMATCH_MODES,
# so a new mode is one more entry there (plus whatever new rules the engine needs).
QUICKMATCH_MODES = {
    "classic": {
        "name": "Classic",
        "steps": 3,  # steps in a row an attack needs to score (a step is won when the picks differ)
        "goals_to_win": 3,  # first to this many goals wins straight away
        "max_attacks": 10,  # attacks each player gets; then the higher score wins
        "win_pack": 3,  # clubs in the pack the winner opens
        "win_coins": 100,
        "draw_pack": 1,  # clubs in the pack each player opens after a draw
        "draw_coins": 50,
    },
}
QUICKMATCH_DEFAULT_MODE = "classic"
QM_KEY = "catchcoins_quickmatch_ready"  # when this player may play another quick match
QM_COOLDOWN = timedelta(minutes=30)  # starts when a match ends, for both players
QM_PICK_TIME = 20  # seconds to pick (nobody picking = a random pick)
QM_MISS_LIMIT = 2  # missed picks in a row before a player forfeits
QM_REQUEST_TIME = 60  # seconds a friend challenge stays open
QM_DIRS = ("left", "centre", "right")
QM_LABEL = {"left": "Left", "centre": "Centre", "right": "Right"}
QM_EMOJI = {"left": "⬅️", "centre": "⬆️", "right": "➡️"}
QM_BOT_LEAN = 0.3  # how much the bot leans against your habits (0 = purely random)
QM_BOT_MIN_HISTORY = 3  # the bot needs this many of your picks before it notices a habit
QM_ACTIVE_LIMIT = 3600  # seconds after which a stuck "already in a match" mark is ignored

# Blur mode (/guess blur): the logo starts fully blurred and sharpens every 4 seconds. Faster answers pay more.
BLUR_COMMAND = "blur"
BLUR_TIME = 60  # seconds a blur round stays open (the picture is sharp at 40 s, then 20 more seconds to answer)
BLUR_COOLDOWN = 30  # seconds before the same person can start another blur round
BLUR_STEP_SECONDS = 4  # the picture gets clearer this often
BLUR_STEPS = 10  # 100% blur down to 0% in this many steps (10% each)
BLUR_MAX_RADIUS = 30  # blur strength at 100% (0 = not blurred at all)
# What a plain club pays by how blurred the picture is when you answer: (blur at least this %, coins). Below the last line you get
# BLUR_FINAL_REWARD. With 4 second steps: 15 coins until 12 s, 10 until 24 s, 5 until 40 s, then 3. Legacy, featured and tier bonuses are added on top.
BLUR_REWARDS = ((80, 15), (50, 10), (10, 5))
BLUR_FINAL_REWARD = 3

# Penalty shootouts (/penalty bot, /penalty endless, /penalty friend)
PENALTY_COOLDOWN = timedelta(minutes=20)  # each mode (bot, endless, friend) has its own timer
PENALTY_KEY = "catchcoins_penalty_ready"  # saved per mode, e.g. catchcoins_penalty_ready_bot
ENDLESS_BEST_KEY = "catchcoins_endless_best"
PENALTY_KICKS = 5  # kicks each in /penalty bot and /penalty friend
PENALTY_WIN_GOALS = 3  # goals needed to win /penalty bot
PENALTY_LONG_KICKS = 10  # kicks in a long /penalty bot game (long: true)
PENALTY_LONG_WIN_GOALS = 7  # goals needed to win a long /penalty bot game
PENALTY_LONG_PACK = 5  # clubs in the pack for winning a long /penalty bot game
PENALTY_PASS_LONG_WIN_GOALS = 6  # Penalty Pass: goals needed to win a long /penalty bot game (instead of PENALTY_LONG_WIN_GOALS)
PENALTY_WINDOW = timedelta(minutes=20)  # tries in /penalty bot, long and endless refill this long after the first one is used
PENALTY_WINDOW_KEY = "catchcoins_penalty_window"
PENALTY_TRIES = {"bot": (2, 3), "long": (1, 2), "endless": (1, 2), "keeper": (1, 2)}  # tries per window: (normal, with the Penalty Pass)
FREEPLAY_PACK_CHANCE = 1 / 10  # /penalty freeplay: chance per goal of a lucky one-club pack
FREEPLAY_COINS_GOAL = 1  # coins per goal in /penalty freeplay
FREEPLAY_COINS_WIN = 5  # extra coins for winning a /penalty freeplay game
FREEPLAY_PACK_SIZE = 1  # clubs in that lucky pack
PENALTY_BOT_COINS = 5  # coins per goal in /penalty bot (win or lose)
PENALTY_BOT_PACK = 3  # clubs in the pack for winning /penalty bot
PENALTY_PERFECT_PACK = 5  # clubs in the pack for a perfect /penalty bot game (all 5 kicks scored)
PENALTY_ENDLESS_COINS = 10  # coins per goal in /penalty endless
PENALTY_ENDLESS_PACK = 3  # clubs in the pack for a long enough /penalty endless run
PENALTY_ENDLESS_PACK_STREAK = 10  # goals in a row needed for that pack
PENALTY_FRIEND_PACK = 5  # clubs in the pack for winning /penalty friend
PENALTY_PASS_COINS = 5  # Penalty Pass: extra coins for every win in /penalty bot, friend, endless and goalkeeper
PENALTY_PASS_PANENKA = 1 / 18  # Penalty Pass: Panenka chance per kick (instead of PANENKA_CHANCE)
FREEPLAY_PACK_CHANCE_PASS = 1 / 5  # Penalty Pass: lucky club chance per goal in /penalty freeplay
PENALTY_MIN_BET = 100  # the smallest bet in /penalty friend (each player puts in the same amount)
PENALTY_BET_MAX = 1_000_000  # the biggest bet a player can type in. The winner takes both stakes.
QSTATS_KEY = "catchcoins_progress"  # lifetime counters used to unlock frames (bot wins, best streak, ...)
FRAME_HOT_STREAK = 20  # endless streak that unlocks the Hot streak frame
FRAME_PITCH_WINS = 25  # /penalty bot wins that unlock the Pitch frame
FRAME_MIDNIGHT_STREAK = 30  # daily streak that unlocks the Midnight frame
PRISMATIC_PACK_PRICE = 10000  # price of a prismatic pack in /club shop (one guaranteed prismatic club, may be a duplicate)
COSMIC_PACK_PRICE = 15000  # price of a cosmic pack in /club shop (one guaranteed cosmic club, may be a duplicate)
SHINY_PACK_PRICE = 1250  # price of a shiny pack in /club shop (one guaranteed shiny club, may be a duplicate)
SPOTLIGHT_KEY = "catchcoins_spotlight"  # saved per player: {club id: copies bought}
SPOTLIGHT_LIMIT = 2  # copies of each spotlight club one player can buy
SPOTLIGHT_MAX = 5  # most spotlight clubs shown in the shop (the menu holds 25 choices; the other items take some, so it is lowered below SHOP_ITEMS)
STREAK_REVIVE_PRICE = 1000  # price of the Streak Revive Token in /club shop (you can hold 1 at a time)
FRAME_GLASS_LOGOS = 2  # whole logos you must finish to unlock the Stained glass frame
XP_BOOST_KEY = "catchcoins_xp_boost"  # saved per player: when their club pass XP Boost ends
XP_BOOST_PRICE = 3000  # price of the XP Boost in /club shop (used the moment it is bought)
ENERGY_REFILL_PRICE = 3000  # price of the Season Energy Refill in /derbyclash shop (fills the Season energy at once, 1 a day)
ENERGY_PACK_PRICE = 750  # price of the Small Energy Pack (+ENERGY_PACK_AMOUNT Season energy at once, at most ENERGY_PACK_DAILY a day)
ENERGY_PACK_AMOUNT = 5
ENERGY_PACK_DAILY = 2  # most packs a player can buy per UK day
ENERGY_PACK_KEY = "catchcoins_energy_pack"  # per player: {"day": UK date, "n": packs bought that day}
BIG_PACK_PRICE = 1250  # price of the Big Energy Pack
BIG_PACK_AMOUNT = 10
BIG_PACK_DAILY = 1
BIG_PACK_KEY = "catchcoins_big_energy_pack"  # same shape as ENERGY_PACK_KEY
ENERGY_REFILL_DAILY = 1  # the Season Energy Refill can be bought this many times a UK day
ENERGY_REFILL_KEY = "catchcoins_energy_refill"  # same shape as ENERGY_PACK_KEY
PACK_SPECS = {  # the energy items with a daily limit: item key -> (energy given, most a day, where today's count is kept)
    "energy_pack": (ENERGY_PACK_AMOUNT, ENERGY_PACK_DAILY, ENERGY_PACK_KEY),
    "big_energy_pack": (BIG_PACK_AMOUNT, BIG_PACK_DAILY, BIG_PACK_KEY),
    "energy_refill": (None, ENERGY_REFILL_DAILY, ENERGY_REFILL_KEY),  # fills to the max, so no amount
}
XP_BOOST_HOURS = 1  # how long a boost lasts
XP_BOOST_FACTOR = 2  # club pass XP is multiplied by this while a boost runs
PASS_KEY = "catchcoins_pass"  # saved per player: {"xp": {pass id: xp}, "claimed": {pass id: [tier ids]}}
CRAFTS_KEY = "catchcoins_crafts"  # saved per player: {club id: times crafted with /club rankup}
PASS_FRAMES = ("aurora", "lava", "artdeco", "blossom", "frost", "circuit")  # frames that only come from the club pass
PASS_FRAME_NOTE = "obtainable through club pass"
PASS_XP = {"normal": 1, "legacy": 2, "shiny": 2, "prismatic": 3, "cosmic": 3, "darkvoid": 4, "eclipse": 4, "supernova": 5}  # club pass XP per club received (no stacking)
FRAME_PUZZLE_WINS = 50  # puzzles (normal or hard) you must win to unlock the Puzzle master frame
FRAME_PUZZLE_OLD = 25  # the old rule: players who already had this many wins when the rule changed keep the frame (see puzzle_frame_earned)
FRAME_SCOUTS = 50  # scouting missions (any mode, failed ones too) that unlock the Cloud Nine frame
FRAME_GLOVES_SAVES = 100  # saves in /penalty goalkeeper that unlock the Golden gloves frame
FRAME_ODYSSEYS = 5  # the old rule for the Tidebound frame (5 Odysseys finished): players who reached it keep the frame. Now: win one with all 3 clubs alive
STATS_KEY = "catchcoins_penalty_stats"  # wins and games for /penalty bot and /penalty friend
PENALTY_PICK_TIME = 20  # seconds each player has to pick a direction in /penalty friend
PENALTY_IDLE_TIME = 60  # seconds before a solo shootout is abandoned
PENALTY_REQUEST_TIME = 60  # seconds a friend challenge stays open
DIRECTIONS = ("left", "middle", "right")
# /penalty goalkeeper: you dive, the bot shoots. 6 zones (top row, then bottom row, each left to right).
KEEPER_SHOTS = 5  # shots you face
KEEPER_WIN_SAVES = 2  # saves needed to win
KEEPER_SAVE_COINS = 10  # coins for every save (win or lose)
KEEPER_PACK = 3  # clubs in the prize pack for a win
KEEPER_CLEAN_PACK = 5  # clubs in the prize pack for a clean sheet (saving every shot)
KEEPER_CLEAN_COINS = 250  # extra coins for a clean sheet
KEEPER_HINT_ACCURACY = 0.75  # the run-up hint names the right box this often (otherwise it names one of the other 5)
KEEPER_MISS_CHANCE = 1 / 25  # each shot, the taker misses the goal completely (a free point for the keeper)
KEEPER_NEAR_CHANCE = 0.20  # diving to a zone next to the ball gives this chance of a fingertip save
LEADERBOARD_MIN_GAMES = 10  # games you need before you can appear in the win rate leaderboard
DIRECTION_EMOJI = {"left": "⬅️", "middle": "⬆️", "right": "➡️"}
PANENKA_CHANCE = 1 / 20  # chance per kick that the shooter sees a secret Panenka button (always a goal)

RESET_COINS_PER_COPY = 1  # coins /club resetprogress gives back for every club copy that gets wiped
ADMIN_USER_IDS: set[int] = set()  # extra Discord user ids allowed to use /club resetprogress (the bot owner always can)

COLLECTION_PER_PAGE = 15  # clubs shown per page in /club collection (family headers don't count)
OWNED_MARK = "✅"  # shown in front of clubs you have found in /club collection
MISSING_MARK = "⬜"  # shown in front of clubs you haven't found (their names are shown)
LEGACY_MARK = "(⭐)"  # shown in front of legacy clubs
SECRET_MARK = "(🟣)"  # shown in front of secret clubs
FEATURED_MARK = "(🔥)"  # shown in front of featured clubs in /club collection
NO_FAMILY_TITLE = "Other clubs"  # heading for clubs without a family


def is_other_name(name) -> bool:
    """True for a family that is called "Other clubs" (or "Other"): it is treated like clubs without a family."""
    return (name or "").strip().lower() in ("other clubs", "other")

GALLERY_COLS = 5
GALLERY_ROWS = 3
GALLERY_PER_PAGE = GALLERY_COLS * GALLERY_ROWS
GALLERY_SLOT_W = 230
GALLERY_SLOT_H = 250
GALLERY_PAD = 24
GALLERY_HEADER = 140

FAVOURITES_KEY = "catchcoins_favourites"
FAVOURITE_SLOTS = 3
THEME_KEY = "catchcoins_theme"
DEFAULT_THEME = "dark"
FRAME_KEY = "catchcoins_frame"
TITLE_KEY = "catchcoins_album_title"
SHOWCASE_TILE = 420  # size of the 1st place picture in /club showcase
SHOWCASE_SIDE = 320  # size of the 2nd and 3rd place pictures
SHOWCASE_PAD = 30
SHOWCASE_BELOW = 56  # space between a picture (and its frame) and its podium block
SHOWCASE_GAP = 90  # space between pictures
SHOWCASE_MARGIN = 60  # space at the left and right edges
SHOWCASE_TOP = 120  # space above the 1st place picture (room for its star and a big frame)
SHOWCASE_BOTTOM = 40
# Podium order left to right: (favourite slot, picture size, block height, block colour, block edge)
SHOWCASE_PODIUM = (
    (1, SHOWCASE_SIDE, 110, (196, 202, 216), (120, 126, 142)),  # 2nd place
    (0, SHOWCASE_TILE, 150, (255, 205, 60), (170, 120, 20)),  # 1st place
    (2, SHOWCASE_SIDE, 80, (205, 127, 50), (130, 76, 20)),  # 3rd place
)

THEMES = {
    "cream": {
        "bg": (243, 233, 212),
        "slot": (252, 247, 234),
        "line": (190, 170, 130),
        "text": (60, 48, 30),
        "accent": (150, 60, 40),
    },
    "parchment": {
        "bg": (232, 216, 185),
        "slot": (244, 232, 205),
        "line": (170, 140, 95),
        "text": (70, 50, 28),
        "accent": (140, 70, 40),
    },
    "sky": {
        "bg": (218, 234, 248),
        "slot": (238, 246, 253),
        "line": (140, 180, 215),
        "text": (28, 50, 80),
        "accent": (40, 110, 190),
    },
    "lavender": {
        "bg": (232, 226, 246),
        "slot": (245, 242, 252),
        "line": (180, 168, 214),
        "text": (50, 40, 80),
        "accent": (110, 80, 190),
    },
    "dark": {
        "bg": (24, 26, 31),
        "slot": (38, 41, 48),
        "line": (70, 74, 86),
        "text": (235, 235, 240),
        "accent": (120, 170, 255),
    },
    "gold": {
        "bg": (46, 36, 14),
        "slot": (70, 56, 24),
        "line": (150, 120, 50),
        "text": (252, 236, 190),
        "accent": (255, 205, 70),
    },
    "pitch": {
        "bg": (18, 64, 32),
        "slot": (28, 92, 48),
        "line": (80, 150, 100),
        "text": (240, 250, 240),
        "accent": (250, 240, 120),
    },
    "night": {
        "bg": (14, 18, 44),
        "slot": (24, 32, 72),
        "line": (60, 80, 150),
        "text": (225, 232, 255),
        "accent": (140, 190, 255),
    },
    "volcano": {
        "bg": (26, 13, 9),
        "slot": (52, 25, 16),
        "line": (150, 62, 26),
        "text": (255, 228, 202),
        "accent": (255, 112, 28),
    },
    "cyber": {
        "bg": (8, 7, 18),
        "slot": (20, 17, 40),
        "line": (150, 48, 170),
        "text": (226, 250, 255),
        "accent": (0, 228, 255),
    },
    "ink": {
        "bg": (10, 10, 10),
        "slot": (26, 26, 26),
        "line": (84, 84, 84),
        "text": (246, 246, 246),
        "accent": (190, 190, 190),
    },
    "rossoneri": {
        "bg": (18, 9, 10),
        "slot": (42, 14, 17),
        "line": (128, 30, 36),
        "text": (246, 238, 238),
        "accent": (228, 42, 48),
    },
    "amethyst": {
        "bg": (28, 16, 48),
        "slot": (48, 29, 80),
        "line": (116, 84, 176),
        "text": (242, 232, 255),
        "accent": (236, 196, 92),
    },
}

# Showcase frames: name shown in /club frame. The last four are unlocked by owning a club of that kind.
FRAMES = {
    "none": "No frame",
    "gold": "Gold",
    "ruby": "Ruby",
    "neon": "Neon",
    "shiny": "Shiny",
    "legacy": "Legacy",
    "prismatic": "Prismatic",
    "cosmic": "Cosmic",
    "eclipse": "Eclipse",
    "supernova": "Supernova",
    "questmaster": "Quest Master",
    "hotstreak": "Hot streak",
    "pitch": "Pitch",
    "midnight": "Midnight",
    "rosegold": "Rose gold",
    "hattrick": "Hat-trick",
    "collector_silver": "Collector silver",
    "collector_gold": "Collector gold",
    "puzzlemaster": "Puzzle master",
    "stainedglass": "Stained glass",
    "goldengloves": "Golden gloves",
    "cloud": "Cloud Nine",
    "tidebound": "Tidebound",
    "champion": "Champion",
    "aurora": "Aurora",
    "lava": "Lava",
    "artdeco": "Art deco",
    "blossom": "Cherry blossom",
    "frost": "Frost",
    "circuit": "Circuit",
}
# how to unlock a frame is only shown once somebody picks a frame they haven't unlocked (see frame_lock_reason)
DEFAULT_FRAMES = ("none", "gold", "ruby", "neon")  # everybody has these
# frame -> what you must own. A tier frame needs a copy of that tier; "legacy" needs any legacy club.
FRAME_UNLOCKS = {
    "shiny": "shiny_count",
    "legacy": "legacy",
    "prismatic": "prismatic_count",
    "cosmic": "cosmic_count",
    "eclipse": "eclipse_count",
    "supernova": "supernova_count",
}
OWNERSHIP_FRAMES = set(FRAME_UNLOCKS) | {"rosegold", "collector_silver", "collector_gold"}  # lost if progress is reset
FRAME_COLORS = {  # body, highlight, shadow
    "gold": ((196, 150, 40), (255, 230, 150), (120, 84, 16)),
    "ruby": ((176, 24, 58), (255, 128, 152), (96, 8, 28)),
}

KIND_COLORS = {
    "normal": ((28, 31, 40), (48, 53, 68)),
    "secret": ((34, 10, 62), (132, 56, 206)),
    "legacy": ((72, 54, 14), (168, 126, 36)),
    "featured": ((64, 16, 8), (226, 88, 18)),
    "bloodmoon": ((46, 4, 10), (178, 22, 36)),  # a natural spawn of a Sacrifice Altar club during the Blood Moon
}
BLOOD_MOON_WEIGHT = 3  # Blood Moon: the clubs on the altar spawn this many times more often

# Shop, daily pack and weekly quests
INVENTORY_KEY = "catchcoins_inventory"  # packs and tokens bought in /club shop
DAILY_PACK_KEY = "catchcoins_daily_pack"
DAILY_PACK_COOLDOWN = timedelta(hours=24)
DAILY_PACK_SIZE = 3  # clubs in /clubpack daily
PACK_GROUP = "clubpack"  # the /clubpack command group (daily and weekly packs)
WEEKLY_PACK_KEY = "catchcoins_weekly_pack"
WEEKLY_PACK_COOLDOWN = timedelta(days=7)  # counted from your last claim, like /earncoins weekly
WEEKLY_PACK_SIZE = 3  # clubs in /clubpack weekly (all shiny)
WEEKLY_PACK_PRISMATIC = 0.25  # chance that one of them is prismatic instead of shiny
SHOP_BULK = (1, 5, 10)  # the "Buy x1 / x5 / x10" buttons in /club shop
DERBY_SHOP_BULK = (1, 2, 3)  # the "Buy x1 / x2 / x3" buttons in /derbyclash shop (the items there cost more)
PENALTY_PASS_PRICE = 25000  # price of the Penalty Pass in /club shop (bought once, kept for good)

PUZZLE_KEY = "catchcoins_puzzle"
PUZZLE_COOLDOWN = timedelta(minutes=15)  # a new /club puzzle every 15 minutes, counted from when you first open it
HARDPUZZLE_COOLDOWN = timedelta(minutes=30)  # a new /club puzzle-hard every 30 minutes (each puzzle has its own timer)
PUZZLE_GRID = 4  # the logo is cut into GRID x GRID squares (4 x 4 = 16)
PUZZLE_REVEAL = (3, 5, 8)  # squares shown on try 1, try 2 and try 3
PUZZLE_TRIES = len(PUZZLE_REVEAL)  # tries per puzzle (3)
PUZZLE_REWARDS = (50, 25, 15)  # coins for winning on try 1, 2 and 3 (you also get the club)
PUZZLE_LOSS_COINS = 10  # coins you get for losing (no club)
PUZZLE_MIN_FILL = 0.06  # a square needs at least this share of logo in it before it can be revealed
PUZZLE_FIRST_FILL = 0.25  # the very first square shown is picked from squares at least this full (if there are any)
PUZZLE_SIZE = 720  # width and height of the puzzle picture
PUZZLE_PAD = 40  # empty space round the logo in the puzzle picture

# League logo fragments: every league logo (added in the admin panel) is cut into 16 fragments that drop at random.
FRAGMENT_KEY = "catchcoins_fragments"  # saved per player: {logo id: [fragment numbers]}
FRAGMENT_COUNT = PUZZLE_GRID * PUZZLE_GRID  # fragments per logo
FRAGMENT_CHANCE = 1 / 50  # chance per counted interaction (a catch, a win, a daily claim, ...) of a new fragment
FRAGMENT_COMPLETE_COINS = 10000  # coins for finishing a whole logo (the same for every logo)
FRAGMENT_COMPLETE_PACKS = 1  # prismatic packs (put in the inventory) for finishing a whole logo
FRAGMENT_COMPLETE_CHESTS = 1  # Ultra Attack Chests (put in the inventory) for finishing a whole logo
FRAGMENT_SHOP_KEY = "catchcoins_fragment_shop"
FRAGMENT_SHOP_PRICE = 5000  # price of the League Fragment in /club shop
FRAGMENT_SHOP_LIMIT = 2  # League fragments you can buy per week
PUZZLE_BG = (92, 96, 108)  # background colour of the puzzle picture

# Hard puzzle (/club puzzle-hard): two blurry squares of a logo, one guess, a partial name is enough.
HARDPUZZLE_KEY = "catchcoins_hardpuzzle"
HARDPUZZLE_SQUARES = 2  # squares of the logo that are shown
HARDPUZZLE_BLUR = 3  # how much the picture is blurred (0 = not at all)
HARDPUZZLE_COINS = 150  # coins for a win (you also get the club and its club pass XP). A loss pays nothing
HARDPUZZLE_GENERIC = {  # words that never count as a guess on their own (they are in too many club names)
    "fc", "cf", "ac", "as", "sc", "afc", "ssc", "ss", "us", "ud", "cd", "sd", "sv", "vfb", "vfl", "fk", "bk", "sk", "kv", "rc", "rcd",
    "real", "city", "united", "town", "club", "sporting", "athletic", "atletico", "olympique", "borussia", "dynamo", "dinamo",
    "rapid", "royal", "red", "bayer", "manchester", "london", "de", "da", "do", "di", "del", "la", "le", "the", "of", "and", "sport",
    "association", "football", "calcio", "futbol", "ssd",
}

# Lottery (/club lottery): pick a box, one of them holds a random club.
LOTTERY_KEY = "catchcoins_lottery"  # saved per player: {"day": UK date, "plain": plays today, "gold": gold plays today, "free": free plays today}
LOTTERY_PRICE = 100  # coins for one play of the normal lottery (a Lottery Ticket pays for a play too)
LOTTERY_BOXES = 3  # boxes in the normal lottery: 1 club, the rest empty
LOTTERY_FREE_DAILY = 1  # free normal plays a day for everyone (paid and ticket plays have no daily limit)
GOLD_TICKET_PRICE = 500  # price of a Gold Lottery Ticket in /club shop
GOLD_BOXES = 5  # boxes in the gold lottery: every box has a club and one of them is always shiny (or better)

QUESTS_KEY = "catchcoins_quests"
QUEST_REWARDS = {"easy": 100, "medium": 250, "hard": 500}  # coins per finished quest
AUCTION_SELL_QUEST_PRICE = 1000  # the "sell a club for ..." quest
QUEST_BONUS = 2500  # extra coins for finishing all of a week's quests
QUEST_BONUS_ITEMS = (("prismatic_pack", 1),)  # ...plus these stored items
QUEST_COUNTS = (("easy", 4), ("medium", 3), ("hard", 3))  # quests each player gets every week
DAILY_QUESTS_KEY = "catchcoins_daily_quests"  # saved per player: {"day": UK date, "quests": [...], "bonus": bool}
DAILY_QUEST_COUNTS = (("easy", 3), ("medium", 2))  # quests each player gets every day (same coins per quest as the weekly ones)
DAILY_QUEST_BONUS = 1000  # extra coins for finishing all of a day's quests
DAILY_QUEST_BONUS_ITEMS = (("club_pack", 1),)  # ...plus these stored items
QUEST_REROLL_PRICE = 500  # price of a reroll token in /club shop
QUEST_REROLL_LIMIT = 2  # rerolls a player can use per week
QUEST_SPEED = {"easy": 10, "medium": 7, "hard": 5}  # seconds for the "catch a club fast" quests (the quest ids speed5/4/3 are old names, kept so saved quests still work)
FAMILY_QUEST_GROUPS = ["Italy", "England", "Spain", "Germany", "France", "National", "Other"]  # "Other" = no family

SHOP_ITEMS = {
    "club_pack": {
        "name": "Club Pack",
        "emoji": "📦",
        "price": PACK_PRICE,
        "info": f"{PACK_SIZE} random clubs",
    },
    "legacy_pack": {
        "name": "Legacy Pack",
        "emoji": "⭐",
        "price": LEGACY_PACK_PRICE,
        "info": "1 random legacy club",
    },
    "shiny_pack": {
        "name": "Shiny Pack",
        "emoji": "💎",
        "price": SHINY_PACK_PRICE,
        "info": "1 random shiny club",
    },
    "prismatic_pack": {
        "name": "Prismatic Pack",
        "emoji": "🌈",
        "price": PRISMATIC_PACK_PRICE,
        "info": "1 random prismatic club, guaranteed",
    },
    "cosmic_pack": {
        "name": "Cosmic Pack",
        "emoji": "🌌",
        "price": COSMIC_PACK_PRICE,
        "info": "1 random cosmic club, guaranteed",
    },
    "lottery_ticket": {
        "name": "Lottery Ticket",
        "emoji": "🎫",
        "price": LOTTERY_PRICE,
        "info": f"1 play in /club lottery: {LOTTERY_BOXES} boxes, 1 club",
        "noshop": True,  # no longer sold (tickets you already hold still work)
    },
    "gold_ticket": {
        "name": "Gold Lottery Ticket",
        "emoji": "🥇",
        "price": GOLD_TICKET_PRICE,
        "info": f"1 gold play in /club lottery: {GOLD_BOXES} boxes, all clubs, one always shiny",
        "noshop": True,  # no longer sold (tickets you already hold still work)
    },
    "quest_reroll": {
        "name": "Quest Reroll",
        "emoji": "🔄",
        "price": QUEST_REROLL_PRICE,
        "info": f"swap one unfinished weekly quest in /quests weekly (max {QUEST_REROLL_LIMIT} a week)",
    },
    "streak_revive": {
        "name": "Streak Revive Token",
        "emoji": "❤️‍🔥",
        "price": STREAK_REVIVE_PRICE,
        "info": "Saves your /earncoins daily streak the next time you would lose it (hold 1 at a time)",
        "hold_max": 1,
    },
    "family_fragment": {
        "name": "League Fragment",
        "emoji": "🧩",
        "price": FRAGMENT_SHOP_PRICE,
        "info": f"A random league logo fragment you don't have yet (max {FRAGMENT_SHOP_LIMIT} a week)",
        "limit_week": FRAGMENT_SHOP_LIMIT,
    },
    "xp_boost": {
        "name": "XP Boost",
        "emoji": "⚡",
        "price": XP_BOOST_PRICE,
        "info": f"Doubles your club pass XP for {XP_BOOST_HOURS} hour{'s' if XP_BOOST_HOURS != 1 else ''}, starting right away",
        "instant": True,
    },
    "penalty_pass": {
        "name": "Penalty Pass",
        "emoji": "🎟️",
        "price": PENALTY_PASS_PRICE,
        "info": "Yours forever: more /penalty tries, +5 coins per win, better Panenka and lucky odds",
        "once": True,
        "details": [
            "3 /penalty bot tries every 20 minutes (instead of 2)",
            "2 long /penalty bot games every 20 minutes (instead of 1)",
            "2 /penalty endless tries every 20 minutes (instead of 1)",
            "/penalty endless: your first miss in a run is forgiven (a second chance)",
            f"Long /penalty bot games: score {PENALTY_PASS_LONG_WIN_GOALS} to win (instead of {PENALTY_LONG_WIN_GOALS})",
            "2 /penalty goalkeeper tries every 20 minutes (instead of 1)",
            f"+{PENALTY_PASS_COINS} coins for every win in /penalty bot, friend, endless and goalkeeper",
            "Panenka chance of 1 in 18 (instead of 1 in 20)",
            "Lucky club in /penalty freeplay: 1 in 5 goals (instead of 1 in 10)",
        ],
    },
    "attack_chest": {
        "name": "Attack Chest",
        "emoji": "⚔️",
        "price": 2000,
        "info": "1 random Derby Clash attack you don't own yet. Open it from /club inventory",
        "derby_cap": True,
        "shop": "derby",
        "group": "ATTACKS",
    },
    "attack_chest_plus": {
        "name": "Attack Chest Plus",
        "emoji": "🗡️",
        "price": 5000,
        "info": "1 attack you don't own: 65% rare, 30% legendary, 5% ultimate. Open it from /club inventory",
        "derby_cap": True,
        "shop": "derby",
        "group": "ATTACKS",
    },
    "attack_chest_ultra": {
        "name": "Ultra Attack Chest",
        "emoji": "🔱",
        "price": 15000,
        "info": "1 attack you don't own: 75% legendary, 25% ultimate. Open it from /club inventory",
        "derby_cap": True,
        "shop": "derby",
        "group": "ATTACKS",
    },
    "blood_chest": {
        "name": "Blood Moon Chest",
        "emoji": "🩸",
        "price": 4000,
        "info": "1 sangue attack you don't own, all of them equally likely. They only work in /sangue play. Open it from /club inventory",
        "derby_cap": True,
        "shop": "derby",
        "group": "ATTACKS",
    },
    "attack_token": {
        "name": "Attack Token",
        "emoji": "💥",
        "price": 5000,
        "info": "Pick an attack you own: +10 to the active club, +5 to each bench club (max 2 bought)",
        "buy_limit": 2,
        "shop": "derby",
        "group": "CLUB UPGRADES",
    },
    "hp_token": {
        "name": "HP Token",
        "emoji": "💪",
        "price": 5000,
        "info": "+25 HP for good on one copy of a club, in one version (max 2 bought)",
        "buy_limit": 2,
        "shop": "derby",
        "group": "CLUB UPGRADES",
    },
    "shard_box": {
        "name": "Manager Shard Box",
        "emoji": "💠",
        "price": 3000,
        "info": "1 random shard for a manager you haven't unlocked. Open it from /club inventory",
        "derby_cap": True,
        "shop": "derby",
        "group": "MANAGERS",
    },
    "odyssey_charm": {
        "name": "Odyssey Charm",
        "emoji": "🌿",
        "price": 5000,
        "info": "A random charm for /derbyclash odyssey, once per run. A charm you have pays back 1000",
        "derby_cap": True,
        "shop": "derby",
        "group": "ODYSSEY",
    },
    "charm_slot": {
        "name": "Extra Charm Slot",
        "emoji": "🧿",
        "price": 7500,
        "info": "Use it to equip 2 Odyssey charms instead of 1 (you can only have one)",
        "hold_max": 1,
        "derby_once": True,
        "shop": "derby",
        "group": "ODYSSEY",
    },
    "energy_refill": {
        "name": "Season Energy Refill",
        "emoji": "⚡",
        "price": ENERGY_REFILL_PRICE,
        "info": f"Fills your Season energy to the max right away, max {ENERGY_REFILL_DAILY} a day. You aren't charged if it's already full",
        "instant": True,
        "refill": True,
        "shop": "derby",
        "group": "SEASON",
    },
    "energy_pack": {
        "name": "Small Energy Pack",
        "emoji": "🪫",
        "price": ENERGY_PACK_PRICE,
        "info": f"Gives {ENERGY_PACK_AMOUNT} Season energy right away (never above the max), max {ENERGY_PACK_DAILY} a day. You aren't charged if it's already full",
        "instant": True,
        "pack": True,
        "shop": "derby",
        "group": "SEASON",
    },
    "big_energy_pack": {
        "name": "Big Energy Pack",
        "emoji": "🔋",
        "price": BIG_PACK_PRICE,
        "info": f"Gives {BIG_PACK_AMOUNT} Season energy right away, max {BIG_PACK_DAILY} a day. Energy over the max is wasted. You aren't charged if it's already full",
        "instant": True,
        "pack": True,
        "shop": "derby",
        "group": "SEASON",
    },
    "arena_skin": {
        "name": "Arena Skin",
        "emoji": "🏟️",
        "price": 1500,
        "info": "A random arena skin you don't own yet, for your matches. Pick it with /derbyclash skins",
        "derby_cap": True,
        "shop": "derby",
        "group": "COSMETICS",
    },
    "attack_box": {
        "name": "Attack Box",
        "emoji": "🎁",
        "price": 0,
        "info": "Pick 1 of 3 legendary Derby Clash attacks",
        "unavailable": True,
        "noshop": True,
    },
    "cooldown_token": {
        "name": "Cooldown Token",
        "emoji": "⏩",
        "price": 2500,
        "info": "Ends one cooldown at once (Derby Clash, penalties, quick match, puzzles, scouting). Max 1 a day",
        "daily_limit": 1,
    },
    "income_token": {
        "name": "Income Token",
        "emoji": "🪙",
        "price": 10000,
        "info": "Use it from /club inventory on your equipped income club: +250 coins an hour for good (max 2 bought, 2 per club)",
        "buy_limit": 2,
    },
    "redcard_run": {
        "name": "Red Card Run",
        "emoji": "🟥",
        "price": 150,
        "info": "Start a normal Red Card Run right now, no cooldown wait (max 5 a day)",
        "run_mode": "normal",
        "limit_day": 5,
        "noshop": True,  # no longer sold
    },
    "redcard_extreme": {
        "name": "Extreme Extra Try",
        "emoji": "🔥",
        "price": 500,
        "info": "Start an extra EXTREME Red Card Run right now (max 1 a day)",
        "run_mode": "extreme",
        "limit_day": 1,
        "noshop": True,  # no longer sold
    },
    "rc_ticket": {
        "name": "Red Card Run Ticket",
        "emoji": "🟥",
        "price": 0,
        "info": "Starts a normal Red Card Run, no cooldown wait",
        "unavailable": True,
        "noshop": True,
        "run_mode": "normal",
    },
    "rc_extreme_ticket": {
        "name": "Extreme Run Ticket",
        "emoji": "🔥",
        "price": 0,
        "info": "Starts an EXTREME Red Card Run, on top of your daily one",
        "unavailable": True,
        "noshop": True,
        "run_mode": "extreme",
    },
    "spotlight_token": {
        "name": "Spotlight Club Token",
        "emoji": "🌟",
        "price": 0,
        "info": "A free copy of any spotlight club, even one you bought the max of",
        "unavailable": True,
    },
}

SPOTLIGHT_MAX = min(SPOTLIGHT_MAX, 25 - len([item for item in SHOP_ITEMS.values() if not item.get("noshop") and item.get("shop", "club") == "club"]))  # the shop menu holds 25 choices; every other item takes one

CLUB_GROUP = "club"  # the /club command group
QUESTS_GROUP = "quests"  # the /quests command group (weekly and daily quests)
GUESS_GROUP = "guess"  # the /guess command group: club, piece, blur, palette, silhouette, zoom, scramble
GUESS_MODES = ("club", "piece", "blur", "palette", "silhouette", "zoom", "scramble", "marathon")  # the subcommands of /guess, in the order the help shows them
GUESS_COMMAND = "club"


def side_names(count: int):
    return ("Left", "Right") if count <= 2 else ("Left", "Middle", "Right")


GREEN = discord.Color.green()
RED = discord.Color.red()
ORANGE = discord.Color.orange()
GOLD = discord.Color.gold()
SECRET_COLOR = discord.Color.from_rgb(140, 60, 215)
SECRET_OUTLINE = (140, 60, 215)

# The special versions of a club, from most common to rarest. "normal" is a plain club.
TIER_NAME = {"shiny": "Shiny", "prismatic": "Prismatic", "cosmic": "Cosmic", "darkvoid": "Dark Void", "eclipse": "Eclipse", "supernova": "Supernova"}
TIER_EMOJI = {"shiny": "💎", "prismatic": "🌈", "cosmic": "🌌", "darkvoid": "⛓️", "eclipse": "🌑", "supernova": "🔮"}
TIER_REWARD = {"shiny": SHINY_REWARD, "prismatic": PRISMATIC_REWARD, "cosmic": COSMIC_REWARD, "darkvoid": COSMIC_REWARD, "eclipse": ECLIPSE_REWARD, "supernova": SUPERNOVA_REWARD}
TIER_COLOR = {
    "shiny": discord.Color.from_rgb(125, 214, 245),
    "prismatic": discord.Color.from_rgb(236, 100, 220),
    "cosmic": discord.Color.from_rgb(130, 90, 255),
    "darkvoid": discord.Color.from_rgb(190, 40, 52),
    "eclipse": discord.Color.from_rgb(255, 190, 110),
    "supernova": discord.Color.from_rgb(190, 110, 255),
}
TIER_OUTLINE = {"shiny": (130, 225, 255), "prismatic": (255, 110, 225), "cosmic": (150, 110, 255), "darkvoid": (190, 40, 52), "eclipse": (255, 200, 130), "supernova": (200, 140, 255)}
TIER_GLOW = {"shiny": (140, 225, 255), "prismatic": (255, 255, 255), "cosmic": (120, 210, 255), "darkvoid": (255, 60, 70), "eclipse": (255, 190, 110), "supernova": (170, 150, 255)}
TIER_GLOW_STRENGTH = {"shiny": 0.55, "prismatic": 0.8, "cosmic": 1.2, "darkvoid": 1.0, "eclipse": 1.0, "supernova": 1.1}
TIER_SPARKS = {
    "shiny": [(255, 255, 255, 225), (190, 235, 255, 215), (150, 210, 255, 210)],
    "prismatic": [(255, 255, 255, 230), (255, 240, 170, 215), (255, 190, 240, 215)],
    "cosmic": [(255, 255, 255, 230), (200, 230, 255, 220), (220, 190, 255, 215)],
    "darkvoid": [(255, 215, 205, 235), (255, 120, 110, 225), (230, 60, 70, 215)],
    "eclipse": [(255, 255, 255, 235), (255, 230, 180, 225), (255, 200, 130, 215)],
    "supernova": [(255, 255, 255, 235), (190, 235, 255, 225), (255, 190, 235, 215)],
}
ART_TIERS = ("prismatic", "cosmic", "darkvoid", "eclipse", "supernova")  # tiers that get their own background in the gallery and showcase
TIER_FIELD = {"shiny": "shiny_count", "prismatic": "prismatic_count", "cosmic": "cosmic_count", "darkvoid": "darkvoid_count", "eclipse": "eclipse_count", "supernova": "supernova_count"}  # database columns

UID = "catchcoins_give_coin"

log = logging.getLogger("catchcoins")


class _Core:
    """Lets the other files of this package (attacks.py, derby.py) use anything in this file, by name."""

    def __getattr__(self, name):
        try:
            return globals()[name]
        except KeyError:
            raise AttributeError(name) from None


CORE = _Core()
_SIBLINGS: dict = {}


def load_sibling(name: str):
    """Load attacks.py or derby.py from the folder this file is in (once). They share this file's helpers through CORE."""
    module = _SIBLINGS.get(name)
    if module is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{name}.py")
        spec = importlib.util.spec_from_file_location(f"catchcoins_{name}", path)
        module = importlib.util.module_from_spec(spec)
        module.__dict__["CORE"] = CORE
        sys.modules[spec.name] = module
        _SIBLINGS[name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            _SIBLINGS.pop(name, None)
            sys.modules.pop(spec.name, None)
            raise
    return module


async def derby_caps(extra_data) -> dict:
    """How many attack chests / shard boxes are still worth having (the shop stops selling at that point)."""
    try:
        return await load_sibling("derby").shop_caps(extra_data)
    except Exception:
        log.exception("Could not work out the Derby Clash shop limits")
        return {}

USER_LOCKS: dict[int, asyncio.Lock] = {}


def user_lock(user_id: int) -> asyncio.Lock:
    return USER_LOCKS.setdefault(user_id, asyncio.Lock())


def give_coin(sender, instance, created, **kwargs):
    try:
        if not created or instance.spawned_time is None:
            return
        if not settings.currency_name:
            return
        Player.objects.filter(pk=instance.player_id).update(money=F("money") + CATCH_REWARD)
    except Exception:
        log.exception("Could not give catch reward")


async def is_admin(interaction: discord.Interaction) -> bool:
    """The bot owner (or anyone listed in ADMIN_USER_IDS) counts as an admin."""
    if interaction.user.id in ADMIN_USER_IDS:
        return True
    try:
        return await interaction.client.is_owner(interaction.user)
    except Exception:
        log.exception("Could not check the bot owner")
        return False


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", text.lower())


def accepted_answers(club: Club) -> set[str]:
    answers = {normalise(club.name)}
    for part in re.split(r"[,\n]", club.alternative_names):
        answers.add(normalise(part))
    answers.discard("")
    return answers


BLUE_HOUR_SHINY = 3  # Blue Hour: shiny clubs are this many times as likely
SINGULARITY_BOOST = 2  # Singularity Night: cosmic, eclipse and supernova are this many times as likely (1 in 150 becomes 1 in 75...)
EVENT_FLAGS: dict = {"blood_moon": False, "blue_hour": False, "singularity_night": False}  # the special event switches (admin panel: Special events), kept fresh by load_events()
EVENT_CACHE_SECONDS = 10
_events_at: list = [None]


async def load_events(force: bool = False) -> dict:
    """The special event switches from the admin panel (kept for a few seconds). A problem here never breaks anything: the last known state stays."""
    now = time.monotonic()
    if not force and _events_at[0] is not None and now - _events_at[0] < EVENT_CACHE_SECONDS:
        return EVENT_FLAGS
    try:
        row = await SpecialEvents.objects.afirst()
        if row is None:
            row = await SpecialEvents.objects.acreate()
        for key in EVENT_FLAGS:
            EVENT_FLAGS[key] = bool(getattr(row, key))
        _events_at[0] = now
    except Exception:
        log.exception("Could not read the special events")
    return EVENT_FLAGS


def tier_odds() -> tuple:
    """(supernova, eclipse, cosmic, prismatic, shiny) chances right now: the usual ones, changed by Blue Hour and Singularity Night."""
    shiny = SHINY_CHANCE * (BLUE_HOUR_SHINY if EVENT_FLAGS["blue_hour"] else 1)
    boost = SINGULARITY_BOOST if EVENT_FLAGS["singularity_night"] else 1
    return SUPERNOVA_CHANCE * boost, ECLIPSE_CHANCE * boost, COSMIC_CHANCE * boost, PRISMATIC_CHANCE, shiny


def roll_tier() -> str:
    """One roll decides whether a spawned club is normal, shiny, prismatic, cosmic, eclipse or supernova (Blue Hour and Singularity Night change the odds)."""
    supernova, eclipse, cosmic, prismatic, shiny = tier_odds()
    roll = random.random()
    if roll < supernova:
        return "supernova"
    roll -= supernova
    if roll < eclipse:
        return "eclipse"
    roll -= eclipse
    if roll < cosmic:
        return "cosmic"
    roll -= cosmic
    if roll < prismatic:
        return "prismatic"
    roll -= prismatic
    if roll < shiny:
        return "shiny"
    return "normal"


def best_tier(shiny: int, prismatic: int, cosmic: int, eclipse: int = 0, supernova: int = 0, darkvoid: int = 0) -> str:
    if supernova > 0:
        return "supernova"
    if eclipse > 0:
        return "eclipse"
    if darkvoid > 0:
        return "darkvoid"
    if cosmic > 0:
        return "cosmic"
    if prismatic > 0:
        return "prismatic"
    if shiny > 0:
        return "shiny"
    return "normal"


def tier_marks(shiny: int, prismatic: int, cosmic: int, eclipse: int = 0, supernova: int = 0, darkvoid: int = 0) -> str:
    emojis = "".join(
        TIER_EMOJI[tier]
        for tier, amount in (("shiny", shiny), ("prismatic", prismatic), ("cosmic", cosmic), ("darkvoid", darkvoid), ("eclipse", eclipse), ("supernova", supernova))
        if amount
    )
    return f"({emojis}) " if emojis else ""


def tier_counts_text(shiny: int, prismatic: int, cosmic: int, eclipse: int = 0, supernova: int = 0, darkvoid: int = 0) -> str:
    parts = [
        f"x{amount} {TIER_EMOJI[tier]}"
        for tier, amount in (("shiny", shiny), ("prismatic", prismatic), ("cosmic", cosmic), ("darkvoid", darkvoid), ("eclipse", eclipse), ("supernova", supernova))
        if amount
    ]
    return ", ".join(parts)


def club_reward(club: Club, tier: str = "normal") -> int:
    total = 0
    if club.is_legacy:
        total += LEGACY_REWARD
    if club.is_secret:
        total += SECRET_REWARD
    if club.featured:
        total += FEATURED_REWARD
    total += TIER_REWARD.get(tier, 0)
    return total or GUESS_REWARD


def club_mark(club: Club) -> str:
    """The marks shown in front of a club's name: the legacy star and the secret circle."""
    return (f"{LEGACY_MARK} " if club.is_legacy else "") + (f"{SECRET_MARK} " if club.is_secret else "")


def club_kind(club: Club, tier: str) -> str:
    if tier != "normal":
        return tier
    if club.is_secret:
        return "secret"
    if club.featured:
        return "featured"
    if club.is_legacy:
        return "legacy"
    return "normal"


def hard_reward(club: Club, tier: str = "normal") -> int:
    total = HARD_BASE_REWARD
    if club.is_legacy:
        total += LEGACY_REWARD
    if club.is_secret:
        total += SECRET_REWARD
    if club.featured:
        total += FEATURED_REWARD
    return total + TIER_REWARD.get(tier, 0)


def palette_reward(club: Club) -> int:
    """Coins for winning a palette round: a base plus the legacy and featured bonuses (palette rounds are never a special version)."""
    total = PALETTE_BASE_REWARD
    if club.is_legacy:
        total += LEGACY_REWARD
    if club.is_secret:
        total += SECRET_REWARD
    if club.featured:
        total += FEATURED_REWARD
    return total


def club_bonus_reward(club: Club, base: int) -> int:
    """Coins for winning a round that always shows a normal version (silhouette, zoom, scramble): a base plus the legacy and featured bonuses."""
    total = base
    if club.is_legacy:
        total += LEGACY_REWARD
    if club.is_secret:
        total += SECRET_REWARD
    if club.featured:
        total += FEATURED_REWARD
    return total


def blur_percent(elapsed: float) -> int:
    """How blurred the picture is, in percent, this many seconds after the round started."""
    step = min(BLUR_STEPS, int(max(0.0, elapsed) // BLUR_STEP_SECONDS))
    return 100 - step * (100 // BLUR_STEPS)


def blur_reward(club: Club, tier: str, percent: int) -> int:
    """Coins for a correct answer while the picture is this blurred."""
    total = next((coins for least, coins in BLUR_REWARDS if percent >= least), BLUR_FINAL_REWARD)
    if club.is_legacy:
        total += LEGACY_REWARD
    if club.is_secret:
        total += SECRET_REWARD
    if club.featured:
        total += FEATURED_REWARD
    return total + TIER_REWARD.get(tier, 0)


def penalty_wait(extra_data, mode: str):
    """When the cooldown of a penalty mode ends, or None if the player may play it now."""
    raw = (extra_data or {}).get(f"{PENALTY_KEY}_{mode}")
    if not raw:
        return None
    try:
        ready = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return ready if ready > timezone.now() else None


def with_penalty_cooldown(extra_data, mode: str) -> dict:
    data = dict(extra_data or {})
    data[f"{PENALTY_KEY}_{mode}"] = (timezone.now() + PENALTY_COOLDOWN).isoformat()
    return data


def cooldown_text(ready, mode: str) -> str:
    return f"You can play /penalty {mode} again <t:{int(ready.timestamp())}:R>."


def has_pass(extra_data) -> bool:
    """Does this player own the Penalty Pass (bought once in /club shop)?"""
    raw = (extra_data or {}).get(INVENTORY_KEY)
    return isinstance(raw, dict) and isinstance(raw.get("penalty_pass"), int) and raw["penalty_pass"] > 0


def penalty_window(extra_data, bucket: str):
    """(tries used, when this 20 minute window started) for /penalty bot ("bot"), long ("long") or endless. start is None when no window is running."""
    raw = (extra_data or {}).get(PENALTY_WINDOW_KEY)
    entry = raw.get(bucket) if isinstance(raw, dict) else None
    used, start = 0, None
    if isinstance(entry, dict):
        try:
            start = datetime.fromisoformat(entry["start"])
            used = max(0, int(entry.get("used", 0)))
        except (KeyError, ValueError, TypeError):
            start, used = None, 0
    elif bucket in ("bot", "endless"):  # carry over a cooldown that was running from before this update
        ready = penalty_wait(extra_data, bucket)
        if ready:
            start, used = ready - PENALTY_COOLDOWN, 1
    if start is None or timezone.now() >= start + PENALTY_WINDOW:
        return 0, None
    return used, start


def penalty_tries(extra_data, bucket: str):
    """(tries left, tries per window, when they refill or None)."""
    normal, passed = PENALTY_TRIES[bucket]
    limit = passed if has_pass(extra_data) else normal
    used, start = penalty_window(extra_data, bucket)
    refill = start + PENALTY_WINDOW if start is not None else None
    return max(0, limit - used), limit, refill


def with_penalty_try(extra_data, bucket: str) -> dict:
    """Use up one try (this starts the 20 minute window if none is running)."""
    used, start = penalty_window(extra_data, bucket)
    if start is None:
        start, used = timezone.now(), 0
    data = dict(extra_data or {})
    windows = dict(data.get(PENALTY_WINDOW_KEY) or {}) if isinstance(data.get(PENALTY_WINDOW_KEY), dict) else {}
    windows[bucket] = {"start": start.isoformat(), "used": used + 1}
    data[PENALTY_WINDOW_KEY] = windows
    return data


def tries_line(extra_data, bucket: str) -> str:
    left, limit, refill = penalty_tries(extra_data, bucket)
    text = f"🎟️ Tries left: **{left}/{limit}**"
    if refill is not None:
        text += f" • refills <t:{int(refill.timestamp())}:R>"
    return text


def penalty_record(extra_data) -> tuple[int, int]:
    """(wins, games) from /penalty bot and /penalty friend."""
    raw = (extra_data or {}).get(STATS_KEY)
    if isinstance(raw, dict):
        played, won = raw.get("played", 0), raw.get("won", 0)
        if isinstance(played, int) and isinstance(won, int):
            return won, played
    return 0, 0


def with_penalty_result(extra_data, won: bool) -> dict:
    wins, played = penalty_record(extra_data)
    data = dict(extra_data or {})
    data[STATS_KEY] = {"played": played + 1, "won": wins + (1 if won else 0)}
    return data


def record_text(wins: int, played: int) -> str:
    if not played:
        return "no games yet"
    return f"{round(wins / played * 100, 1):g}% · {wins}/{played}"


def shot_row(results, total: int = PENALTY_KICKS) -> str:
    return "".join("⚽" if goal else "🧤" for goal in results) + "⬜" * max(0, total - len(results))


def coins_text(amount: int) -> str:
    return f"{amount} {settings.currency_name}" if settings.currency_name else ""


def club_xp(is_legacy: bool, tier: str = "normal") -> int:
    """Club pass XP for receiving one club: normal 1, legacy or shiny 2, prismatic or cosmic 3, eclipse 4, supernova 5 (never added together)."""
    if tier in ("prismatic", "cosmic", "darkvoid", "eclipse", "supernova"):
        return PASS_XP[tier]
    if tier == "shiny" or is_legacy:
        return PASS_XP["shiny"]
    return PASS_XP["normal"]


class PackLines(list):
    """The lines of an opened pack. `.xp` is the club pass XP those clubs are worth. `.tier` is the version of the pictured club."""

    tier = "normal"

    xp = 0


async def grant_pack(player: Player, size: int):
    """Give a player a pack of random clubs (like a club pack, but free). Returns (lines, featured, image bytes)."""
    rows = [row async for row in Club.objects.filter(enabled=True, is_secret=False).values_list("id", "is_legacy")]
    if not rows:
        return [], None, None
    chosen_ids = pack_sample(rows, size, await moon_ids())
    found = {club.id: club async for club in Club.objects.filter(id__in=chosen_ids)}
    clubs = [found[club_id] for club_id in chosen_ids]
    featured = next((club for club in clubs if club.is_legacy), clubs[0])
    data = await asyncio.to_thread(read_image, featured)
    lines = PackLines()
    for club in clubs:
        star = f"{LEGACY_MARK} " if club.is_legacy else ""
        status = "(New)" if await record_find(player, club, source="pack") else "(Duplicate)"
        lines.append(f"{star}**{club.name}** {status}")
        lines.xp += club_xp(bool(club.is_legacy))
    return lines, featured, data


async def grant_weekly_pack(player: Player, size: int = WEEKLY_PACK_SIZE):
    """The weekly pack: `size` clubs, all shiny, and with a 1 in 4 chance one of them is prismatic instead.
    Returns (lines, featured, image bytes) like grant_pack."""
    rows = [row async for row in Club.objects.filter(enabled=True, is_secret=False).values_list("id", "is_legacy")]
    if not rows:
        return [], None, None
    chosen_ids = pack_sample(rows, size, await moon_ids())
    found = {club.id: club async for club in Club.objects.filter(id__in=chosen_ids)}
    clubs = [found[club_id] for club_id in chosen_ids]
    tiers = ["shiny"] * len(clubs)
    if random.random() < WEEKLY_PACK_PRISMATIC:
        tiers[random.randrange(len(clubs))] = "prismatic"
    best = max(range(len(clubs)), key=lambda i: (tiers[i] == "prismatic", bool(clubs[i].is_legacy), -i))
    featured = clubs[best]
    data = await asyncio.to_thread(read_image, featured)
    lines = PackLines()
    for club, tier in zip(clubs, tiers):
        star = f"{LEGACY_MARK} " if club.is_legacy else ""
        status = "(New)" if await record_find(player, club, tier=tier, source="pack") else "(Duplicate)"
        lines.append(f"{TIER_EMOJI[tier]} {star}**{club.name}** ({TIER_NAME[tier]}) {status}")
        lines.xp += club_xp(bool(club.is_legacy), tier)
    lines.tier = tiers[best]
    return lines, featured, data


def tier_card(data: bytes, club: Club, tier: str) -> bytes:
    """The club's logo on its card for a version (the same picture a spawn or a guess round shows): the shiny, prismatic... art, or the
    plain, featured, legacy (or Blood Moon red) backdrop for a normal copy. The plain logo comes back when the card can't be drawn."""
    try:
        return build_spawn_image(data, moon_kind(club, tier), tier)
    except Exception:
        log.exception("Could not draw the card for %s", getattr(club, "name", "?"))
        return data


def card_filename(club: Club, picture: bytes, original: bytes) -> str:
    """club.png when the card was drawn (it is always a PNG), else the club's own file name."""
    if picture is not original:
        return "club.png"
    return f"club{os.path.splitext(club.image.name)[1] or '.png'}"


def pack_embed(title: str, lines, featured: Club, data: bytes, footer: str, tier: str | None = None):
    tier = tier or getattr(lines, "tier", None) or "normal"
    picture = tier_card(data, featured, tier)
    filename = card_filename(featured, picture, data)
    data = picture
    embed = discord.Embed(title=title, description="\n".join(lines))
    embed.set_image(url=f"attachment://{filename}")
    embed.set_footer(text=f"Pictured: {featured.name} • {footer}")
    return embed, discord.File(io.BytesIO(data), filename=filename)


def clean_title(text: str, limit: int = 24) -> str:
    text = "".join(ch for ch in str(text) if ch.isprintable() and ord(ch) < 0x250)
    return " ".join(text.split())[:limit].strip()


HINT_SHOWN_WORDS = re.compile(r"\(legacy\)|national\s+teams?", re.IGNORECASE)  # always shown in full in a hint and never counted in the letter maths


def hint_letters(name: str) -> int:
    """How many letters a hint shows: the first and the last, plus one more for every 3 letters in the name
    (the words "(LEGACY)" and "National Team" are shown in full, so they are left out of this)."""
    letters = sum(1 for char in HINT_SHOWN_WORDS.sub("", name) if char.isalnum())
    return 2 + max(1, letters // 3)


def club_family_name(club) -> str:
    """The name of a club's family for hints ("Other clubs" when it has none)."""
    try:
        if club.family_id is None:
            return NO_FAMILY_TITLE
        name = (club.family.name or "").strip()
    except Exception:
        return NO_FAMILY_TITLE
    return NO_FAMILY_TITLE if not name or is_other_name(name) else name


def make_hint(name: str) -> str:
    fixed = set()  # the positions of the words that are always shown
    for found in HINT_SHOWN_WORDS.finditer(name):
        fixed.update(range(found.start(), found.end()))
    positions = [index for index, char in enumerate(name) if char.isalnum() and index not in fixed]
    if not positions:
        return name
    revealed = {positions[0], positions[-1]}
    middle = positions[1:-1]
    random.shuffle(middle)
    for index in middle:
        if len(revealed) >= hint_letters(name):
            break
        revealed.add(index)
    tokens = []
    index = 0
    while index < len(name):
        char = name[index]
        if index in fixed:  # a shown word goes in as one piece, its letters not spaced out
            end = index
            while end < len(name) and end in fixed:
                end += 1
            tokens.append(name[index:end])
            index = end
            continue
        if char == " ":
            tokens.append(" ")
        elif char.isalnum():
            tokens.append(char if index in revealed else "_")
        else:
            tokens.append(char)
        index += 1
    return " ".join(tokens)


def read_image(club: Club) -> bytes:
    with club.image.open("rb") as f:
        return f.read()


def get_theme(extra_data) -> dict:
    name = (extra_data or {}).get(THEME_KEY)
    return THEMES.get(name, THEMES[DEFAULT_THEME])


async def record_find(player: Player, club: Club, tier: str = "normal", source: str = "", track: bool = True) -> bool:
    """Add one copy of a club to a player. track=False for copies that are only given back (not a new club for /club last)."""
    ownership, is_new = await ClubOwnership.objects.aget_or_create(player=player, club=club)
    updates = {}
    if not is_new:
        updates["count"] = F("count") + 1
    if tier in TIER_FIELD:
        updates[TIER_FIELD[tier]] = F(TIER_FIELD[tier]) + 1
    if track:  # for /club last: what was gained most recently, in which version, and how
        updates["last_gained_at"] = timezone.now()
        updates["last_tier"] = tier if tier in ("normal", *TIER_FIELD) else "normal"
        updates["last_source"] = source[:24]
    if updates:
        await ClubOwnership.objects.filter(pk=ownership.pk).aupdate(**updates)
    if track:  # Player Levels: clubs won from games and rewards count (catches are counted by fire_quest; packs, shop, trades, auctions and the market never)
        try:
            levels_file = load_sibling("levels")
            if levels_file.counts(source):
                await levels_file.count_find(player)
        except Exception:
            log.exception("Could not count a club for Player Levels")
    if track and source != "trade":  # Collection Bingo: every copy ticks a tile, except copies from a trade or only given back
        try:
            await load_sibling("bingo").on_gain(player, club.id, tier, source)
        except Exception:
            log.exception("Could not tick the bingo card")
    return is_new


def get_font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def fit_text(draw, text: str, font, max_width: int) -> str:
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text + "...", font=font) > max_width:
        text = text[:-1]
    return text + "..."


def diagonal(size) -> Image.Image:
    """A grey gradient running from the top left corner (0) to the bottom right (255)."""
    w, h = size
    return Image.linear_gradient("L").transform(
        (w, h),
        Image.Transform.AFFINE,
        (0, 0, 0, 255 / (2 * w), 255 / (2 * h), 0),
        resample=Image.Resampling.BILINEAR,
    )


def rainbow(size, saturation: int = 110, value: int = 255, span: int = 200) -> Image.Image:
    w, h = size
    hue = diagonal(size).point(lambda v: v * span // 255)
    return Image.merge(
        "HSV", (hue, Image.new("L", (w, h), saturation), Image.new("L", (w, h), value))
    ).convert("RGB")


def noise_field(size, octaves: int = 4) -> Image.Image:
    """Soft cloudy noise (grey image) used for the cosmic nebula and the prismatic wobble."""
    w, h = size
    result = None
    for octave in range(octaves):
        cells = 2 ** (octave + 2)
        layer = Image.effect_noise((cells, cells), 70).resize((w, h), Image.Resampling.BICUBIC)
        result = layer if result is None else Image.blend(result, layer, 0.4 * 0.5 ** (octave - 1))
    return ImageOps.autocontrast(result, cutoff=1)


def prism_stripes(size, cycles: float = 2.2, saturation: int = 205, value: int = 240) -> Image.Image:
    """Diagonal rainbow bands with a slight wobble."""
    w, h = size
    hue = diagonal(size).point(lambda v: int(v * cycles) % 256)
    wobble = noise_field(size, 3).point(lambda v: v // 10)
    hue = ImageChops.add(hue, wobble, 1.0, -12)
    return Image.merge(
        "HSV", (hue, Image.new("L", (w, h), saturation), Image.new("L", (w, h), value))
    ).convert("RGB")


def cosmic_background(size) -> Image.Image:
    w, h = size
    base = ImageOps.colorize(
        Image.linear_gradient("L").resize((w, h)), black=(8, 6, 28), white=(30, 12, 62)
    ).convert("RGB")

    def cloud(power: float, colour, gain: float = 1.0):
        field = noise_field(size, 5).point(lambda v: int(255 * ((v / 255) ** power) * gain))
        return ImageOps.colorize(field, black=(0, 0, 0), white=colour)

    out = ImageChops.screen(base, cloud(2.2, (150, 60, 220)))
    out = ImageChops.screen(out, cloud(2.6, (40, 170, 235), 0.8))
    pink = noise_field(size, 4).point(lambda v: min(255, max(0, v - 150) * 3))
    out = ImageChops.screen(out, ImageOps.colorize(pink, black=(0, 0, 0), white=(160, 50, 120)))

    stars = Image.new("RGBA", size, (0, 0, 0, 0))
    star_draw = ImageDraw.Draw(stars)
    for _ in range(max(30, w * h // 1800)):
        x, y = random.randint(0, w - 1), random.randint(0, h - 1)
        r = random.choice((0, 0, 0, 1))
        star_draw.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, random.randint(110, 255)))
    result = out.convert("RGBA")
    result.alpha_composite(stars.filter(ImageFilter.GaussianBlur(1.6)))
    result.alpha_composite(stars)
    big = ImageDraw.Draw(result, "RGBA")
    for _ in range(max(2, w * h // 60000)):
        draw_sparkle(
            big,
            random.randint(10, max(11, w - 10)),
            random.randint(10, max(11, h - 10)),
            random.randint(5, max(6, min(w, h) // 40)),
            (220, 235, 255, 230),
        )
    return result


def apply_tier(logo: Image.Image, tier: str) -> Image.Image:
    """Give a club logo the look of its tier (tint and glare). Normal logos come back unchanged."""
    if tier == "normal":
        return logo
    logo = logo.convert("RGBA")
    w, h = logo.size
    alpha = logo.getchannel("A")
    rgb = logo.convert("RGB")
    if tier == "shiny":
        ice = ImageOps.colorize(diagonal((w, h)), black=(95, 175, 255), white=(200, 248, 255))
        tinted = Image.blend(rgb, ice, SHINY_STRENGTH)
        tinted = Image.blend(tinted, rainbow((w, h)), SHINY_RAINBOW)
        glare_level = 130
    elif tier == "prismatic":
        tinted = Image.blend(rgb, prism_stripes((w, h), 1.6, 215, 255), PRISMATIC_STRENGTH)
        glare_level = 170
    elif tier == "eclipse":
        tinted = Image.blend(rgb.point(lambda v: int(v * 0.92)), Image.new("RGB", (w, h), (255, 200, 130)), 0.10)
        glare_level = 100
    elif tier == "supernova":
        tinted = Image.blend(rgb, Image.new("RGB", (w, h), (200, 225, 255)), 0.10)
        glare_level = 100
    elif tier == "darkvoid":
        tinted = Image.blend(rgb, Image.new("RGB", (w, h), (190, 20, 30)), 0.12)
        glare_level = 100
    else:
        cosmic = ImageOps.colorize(diagonal((w, h)), black=(150, 90, 255), white=(70, 215, 255))
        tinted = Image.blend(rgb, cosmic, COSMIC_STRENGTH)
        glare_level = 110

    glare = Image.new("L", (w, h), 0)
    ImageDraw.Draw(glare).polygon(
        [(int(w * 0.15), h), (int(w * 0.40), h), (int(w * 0.85), 0), (int(w * 0.60), 0)], fill=glare_level
    )
    glare = glare.filter(ImageFilter.GaussianBlur(max(2, w // 18)))
    glare = ImageChops.multiply(glare, alpha)
    result = tinted.convert("RGBA")
    result.paste(Image.new("RGBA", (w, h), (255, 255, 255, 255)), (0, 0), glare)
    result.putalpha(alpha)
    return result


def add_glow(tile: Image.Image, logo: Image.Image, pos, colour, radius: float, strength: float = 1.0):
    mask = Image.new("L", tile.size, 0)
    mask.paste(logo.getchannel("A"), pos)
    mask = mask.filter(ImageFilter.GaussianBlur(radius))
    if strength != 1.0:
        mask = mask.point(lambda v: min(255, int(v * strength)))
    tile.paste(Image.new("RGBA", tile.size, tuple(colour) + (255,)), (0, 0), mask)


def draw_sparkle(draw, cx, cy, r, fill):
    k = r * 0.22
    draw.polygon(
        [
            (cx, cy - r),
            (cx + k, cy - k),
            (cx + r, cy),
            (cx + k, cy + k),
            (cx, cy + r),
            (cx - k, cy + k),
            (cx - r, cy),
            (cx - k, cy - k),
        ],
        fill=fill,
    )


def add_sparkles(draw, box, count: int, small: int, large: int, palette=None):
    x0, y0, x1, y1 = box
    palette = palette or TIER_SPARKS["shiny"]
    for _ in range(count):
        cx = random.randint(int(x0), int(x1))
        cy = random.randint(int(y0), int(y1))
        r = random.randint(small, large)
        draw_sparkle(draw, cx, cy, r, random.choice(palette))


def draw_secret_mark(draw, cx, cy, r, fill):
    """The secret club mark: a purple diamond with a black centre."""
    draw.polygon([(cx, cy - r), (cx + r * 0.7, cy), (cx, cy + r), (cx - r * 0.7, cy)], fill=fill)
    draw.polygon([(cx, cy - r * 0.45), (cx + r * 0.3, cy), (cx, cy + r * 0.45), (cx - r * 0.3, cy)], fill=(0, 0, 0, 255))


def draw_star(draw, cx, cy, r, fill):
    points = []
    for i in range(10):
        angle = -math.pi / 2 + i * math.pi / 5
        radius = r if i % 2 == 0 else r * 0.45
        points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    draw.polygon(points, fill=fill)


def draw_diamond(draw, cx, cy, r, fill):
    draw.polygon([(cx, cy - r), (cx + r * 0.8, cy), (cx, cy + r), (cx - r * 0.8, cy)], fill=fill)


def draw_flame(draw, cx, cy, r, fill):
    shape = [(0, -1.0), (0.45, -0.35), (0.7, 0.2), (0.45, 0.85), (0, 1.0), (-0.45, 0.85), (-0.7, 0.2), (-0.4, -0.3)]
    draw.polygon([(cx + px * r, cy + py * r) for px, py in shape], fill=fill)


# ---- Eclipse 🌑: the rarest tier (1 in 500). Pure Pillow drawing, no extra libraries. ----
ECLIPSE_GOLD = (255, 214, 150)
ECLIPSE_WHITE = (255, 244, 225)
ECLIPSE_SKY = (3, 3, 6)
ECLIPSE_DISC = (5, 5, 9)


def _layer(size, ss: int = 1) -> Image.Image:
    return Image.new("RGBA", (int(size[0] * ss), int(size[1] * ss)), (0, 0, 0, 0))


def _diamond(draw, x, y, r, fill):
    draw.polygon([(x, y - r), (x + r, y), (x, y + r), (x - r, y)], fill=fill)


def eclipse_corona(size, cx, cy, radius, seed: int = 3) -> Image.Image:
    """A black sky with a golden corona around a dark disc, stars, embers and light rays (RGBA)."""
    w, h = size
    k = radius / 212.0
    img = Image.new("RGB", size, ECLIPSE_SKY)

    def glow(extra, blur, colour, strength):
        mask = Image.new("L", size, 0)
        r = radius + extra * k
        ImageDraw.Draw(mask).ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(max(0.6, blur * k))).point(lambda v: int(v * strength))
        img.paste(colour, (0, 0), mask)

    glow(70, 80, (170, 80, 28), 0.85)
    glow(22, 40, (255, 120, 40), 0.9)
    glow(6, 16, (255, 175, 85), 1.0)
    glow(2, 6, (255, 226, 170), 0.95)
    glow(0, 2.5, (255, 252, 240), 1.0)
    # soft dark edges
    shade = ImageOps.invert(Image.radial_gradient("L")).resize(size, Image.Resampling.BICUBIC)
    shade = shade.point(lambda v: 185 + v * 70 // 255)
    img = ImageChops.multiply(img, Image.merge("RGB", (shade, shade, shade)))
    img = img.convert("RGBA")

    rng = random.Random(seed)
    # long streamers
    streamers = _layer(size)
    sd = ImageDraw.Draw(streamers)
    for _ in range(24):
        a = rng.uniform(0, math.tau)
        half = rng.uniform(0.02, 0.06)
        length = rng.uniform(0.3, 1.1) * radius
        pts = [
            (cx + radius * math.cos(a - half), cy + radius * math.sin(a - half)),
            (cx + (radius + length) * math.cos(a), cy + (radius + length) * math.sin(a)),
            (cx + radius * math.cos(a + half), cy + radius * math.sin(a + half)),
        ]
        sd.polygon(pts, fill=(255, 205, 140, rng.randint(22, 46)))
    img.alpha_composite(streamers.filter(ImageFilter.GaussianBlur(max(1.0, 3 * k))))
    # thin rays that fade out
    rays = _layer(size)
    rd = ImageDraw.Draw(rays)
    for _ in range(34):
        a = rng.uniform(0, math.tau)
        length = rng.uniform(90, 330) * k
        peak = rng.uniform(0.7, 1.0)
        steps = 24
        for step in range(steps):
            t = step / steps
            ra, rb = radius + 6 * k + length * t, radius + 6 * k + length * (t + 1 / steps)
            rd.line(
                [(cx + ra * math.cos(a), cy + ra * math.sin(a)), (cx + rb * math.cos(a), cy + rb * math.sin(a))],
                fill=(255, 222, 170, int(230 * (1 - t) ** 1.3 * peak)),
                width=1,
            )
    img.alpha_composite(rays.filter(ImageFilter.GaussianBlur(0.5)))
    # stars and embers
    dots = _layer(size)
    dd = ImageDraw.Draw(dots)
    for _ in range(max(40, int(150 * w * h / 540000))):
        x, y = rng.uniform(0, w), rng.uniform(0, h)
        r = rng.choice([0.6, 0.8, 0.8, 1.2]) * max(1.0, k * 1.3)
        dd.ellipse([x - r, y - r, x + r, y + r], fill=(255, 245, 230, rng.choice([60, 90, 130, 200])))
    img.alpha_composite(dots)
    embers = _layer(size)
    ed = ImageDraw.Draw(embers)
    for _ in range(max(20, int(70 * w * h / 540000))):
        x, y = rng.gauss(cx, 260 * k), rng.gauss(cy + 20 * k, 190 * k)
        r = rng.choice([1.5, 2, 2.5, 3.5]) * max(0.7, k)
        ed.ellipse([x - r, y - r, x + r, y + r], fill=(255, rng.randint(190, 240), rng.randint(110, 170), rng.choice([110, 170, 230])))
    img.alpha_composite(embers.filter(ImageFilter.GaussianBlur(max(1.0, 4 * k))))
    img.alpha_composite(embers)
    return img


def eclipse_disc(img: Image.Image, cx, cy, radius):
    """What sits behind the club: a soft amber glow (brightest at the rim, no hard edge) and a smaller dark moon
    that is off-centre towards the lower left, so only a dark crescent shows from behind the club."""
    w, h = img.size
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).ellipse([cx - radius * 0.95, cy - radius * 0.95, cx + radius * 0.95, cy + radius * 0.95], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(max(0.6, radius * 0.1)))
    side = max(2, int(2 * radius))
    full = Image.new("L", (w, h), 0)
    full.paste(Image.radial_gradient("L").resize((side, side)), (int(cx - radius), int(cy - radius)))
    warm = Image.merge(
        "RGBA",
        [
            full.point(lambda v: int(14 + v * 0.55)),
            full.point(lambda v: int(8 + v * 0.30)),
            full.point(lambda v: int(4 + v * 0.10)),
            Image.new("L", (w, h), 255),
        ],
    )
    img.paste(warm, (0, 0), mask)
    # the moon: smaller than the club and pushed to the lower left
    ss = 3
    mx, my, moon = cx - 0.32 * radius, cy + 0.22 * radius, radius * 0.85
    moon_mask = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(moon_mask).ellipse([(mx - moon) * ss, (my - moon) * ss, (mx + moon) * ss, (my + moon) * ss], fill=255)
    moon_mask = moon_mask.resize((w, h), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(0.8))
    img.paste(ECLIPSE_DISC + (255,), (0, 0), moon_mask)
    rim = _layer((w, h), ss)  # a thin warm edge on the side that faces the light (upper right)
    ImageDraw.Draw(rim).arc(
        [(mx - moon) * ss, (my - moon) * ss, (mx + moon) * ss, (my + moon) * ss],
        -85, 15, fill=(255, 200, 130, 200), width=max(2, int(radius / 70 * ss)),
    )
    img.alpha_composite(rim.resize((w, h), Image.Resampling.LANCZOS))


def eclipse_ticks(size, cx, cy, radius, ss: int = 2) -> Image.Image:
    """A fine dial of tick marks and two thin rings around the disc."""
    k = radius / 212.0
    layer = _layer(size, ss)
    d = ImageDraw.Draw(layer)
    for i in range(180):
        a = math.radians(i * 2)
        major, mid = i % 15 == 0, i % 5 == 0
        r0 = (radius + 10 * k) * ss
        r1 = r0 + (16 if major else 10 if mid else 5) * k * ss
        alpha = 255 if major else 220 if mid else 160
        d.line(
            [(cx * ss + r0 * math.cos(a), cy * ss + r0 * math.sin(a)), (cx * ss + r1 * math.cos(a), cy * ss + r1 * math.sin(a))],
            fill=ECLIPSE_GOLD + (alpha,),
            width=max(1, int(round((3 if major else 2) * k * ss * 0.75))),
        )
    for rr, alpha, wd in ((radius + 7 * k, 200, 2), (radius + 34 * k, 120, 1)):
        d.ellipse(
            [(cx - rr) * ss, (cy - rr) * ss, (cx + rr) * ss, (cy + rr) * ss],
            outline=ECLIPSE_WHITE + (alpha,),
            width=max(1, int(round(wd * k * ss))),
        )
    return layer.resize(size, Image.Resampling.LANCZOS)


def eclipse_wings(size, cx, cy, radius, ss: int = 2) -> Image.Image:
    """Gold lines with diamond ends on each side, and a column of moon phases on each wing."""
    w, h = size
    k = radius / 212.0
    layer = _layer(size, ss)
    d = ImageDraw.Draw(layer)
    for sgn in (-1, 1):
        x0 = cx + sgn * (radius + 44 * k)
        x1 = cx + sgn * (w / 2 - 58 * k)
        steps = 60
        for step in range(steps):
            t = step / steps
            xa, xb = x0 + (x1 - x0) * t, x0 + (x1 - x0) * (t + 1 / steps)
            alpha = int(230 * (1 - t) ** 0.6)
            d.line([(xa * ss, cy * ss), (xb * ss, cy * ss)], fill=ECLIPSE_GOLD + (alpha,), width=max(1, int(3 * k * ss)))
            for off in (-7, 7):
                d.line(
                    [(xa * ss, (cy + off * k) * ss), (xb * ss, (cy + off * k) * ss)],
                    fill=ECLIPSE_WHITE + (int(alpha * 0.45),),
                    width=max(1, int(k * ss)),
                )
        _diamond(d, x0 * ss, cy * ss, 7 * k * ss, ECLIPSE_WHITE + (255,))
        _diamond(d, x0 * ss, cy * ss, 4 * k * ss, (10, 8, 14, 255))
        _diamond(d, x1 * ss, cy * ss, 5 * k * ss, ECLIPSE_GOLD + (110,))
    # moon phases (the lit side faces outwards on each wing)
    pieces = []
    for sgn in (-1, 1):
        xc = cx + sgn * (((radius + 44 * k) + (w / 2 - 58 * k)) / 2)
        for i, phase in enumerate((0.12, 0.35, 0.55, 0.8)):
            y = cy + (i - 1.5) * 52 * k
            r = 15 * k * ss
            px, py = xc * ss, y * ss
            d.ellipse([px - r - 3 * k * ss, py - r - 3 * k * ss, px + r + 3 * k * ss, py + r + 3 * k * ss], outline=ECLIPSE_GOLD + (200,), width=max(1, int(k * ss)))
            d.ellipse([px - r, py - r, px + r, py + r], fill=(8, 7, 12, 255))
            side = int(2 * r + 4)
            c = r + 2
            lit = Image.new("L", (side, side), 0)
            ld = ImageDraw.Draw(lit)
            ld.pieslice([c - r, c - r, c + r, c + r], -90, 90, fill=255)
            kk = abs(2 * phase - 1) * r
            ld.ellipse([c - kk, c - r, c + kk, c + r], fill=0 if phase < 0.5 else 255)
            if sgn < 0:
                lit = ImageOps.mirror(lit)
            circle = Image.new("L", (side, side), 0)
            ImageDraw.Draw(circle).ellipse([c - r, c - r, c + r, c + r], fill=255)
            lit = ImageChops.multiply(lit, circle)
            pieces.append((lit, (int(px - c), int(py - c))))
    for lit, pos in pieces:
        layer.paste((255, 236, 196, 255), pos, lit)
    return layer.resize(size, Image.Resampling.LANCZOS)


def eclipse_ghosts(size, fx, fy, cx, cy, k) -> Image.Image:
    """Faint lens-flare circles trailing from the flare through the middle."""
    layer = _layer(size, 2)
    d = ImageDraw.Draw(layer)
    vx, vy = cx - fx, cy - fy
    for t, r, alpha, col in (
        (0.55, 26, 50, (255, 200, 120)),
        (1.35, 44, 34, (255, 170, 90)),
        (1.7, 16, 60, (255, 230, 190)),
        (2.0, 60, 22, (255, 190, 110)),
        (2.35, 22, 48, (255, 215, 160)),
    ):
        x, y, rr = (fx + vx * t) * 2, (fy + vy * t) * 2, r * k * 2
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=col + (alpha // 2,), outline=col + (alpha,), width=2)
    return layer.resize(size, Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(0.8))


def eclipse_flare(img: Image.Image, fx, fy, size, colour=ECLIPSE_WHITE):
    """A bright diamond-ring flare: a hot core with four light streaks."""
    layer = _layer(img.size)
    d = ImageDraw.Draw(layer)
    steps = 40
    reach = (size * 2.2, size * 1.1)
    thick = max(1, int(size * 0.045))
    for step in range(steps):
        t = step / steps
        alpha = int(235 * (1 - t) ** 1.6)
        for sgn in (-1, 1):
            d.line(
                [(fx + sgn * reach[0] * t, fy), (fx + sgn * reach[0] * (t + 1 / steps), fy)],
                fill=colour + (alpha,),
                width=thick,
            )
            d.line(
                [(fx, fy + sgn * reach[1] * t), (fx, fy + sgn * reach[1] * (t + 1 / steps))],
                fill=colour + (alpha,),
                width=thick,
            )
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(0.8)))
    for r, blur, strength in ((size * 0.6, size * 0.3, 140), (size * 0.18, size * 0.08, 255)):
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).ellipse([fx - r, fy - r, fx + r, fy + r], fill=strength)
        mask = mask.filter(ImageFilter.GaussianBlur(max(0.5, blur)))
        img.paste(colour + (255,), (0, 0), mask)


def eclipse_fit_logo(source: Image.Image, radius: float, finish: bool = True) -> Image.Image:
    """Scale a club logo so its overall size matches the disc. A round logo fills the disc; other shapes may
    poke slightly past it. Optionally darken it a little and add a thin gold rim light."""
    src = source.convert("RGBA")
    box = src.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox()
    if box is None:
        return src
    src = src.crop(box)
    alpha = src.getchannel("A")
    small = ImageOps.contain(alpha, (96, 96))
    factor = src.width / small.width
    sw, sh = small.size
    far = area = 0
    for index, value in enumerate(small.tobytes()):
        if value > 128:
            area += 1
            far = max(far, (index % sw + 0.5 - sw / 2) ** 2 + (index // sw + 0.5 - sh / 2) ** 2)
    if not area:
        return src
    far = math.sqrt(far) * factor
    equal = math.sqrt(area / math.pi) * factor
    scale = min(radius * 0.99 / equal, radius * 1.12 / far)
    logo = src.resize((max(1, int(src.width * scale)), max(1, int(src.height * scale))), Image.Resampling.LANCZOS)
    if not finish:
        return logo
    a = logo.getchannel("A")
    edge = ImageChops.subtract(a, a.filter(ImageFilter.GaussianBlur(max(2.0, radius / 35))))
    edge = edge.point(lambda v: min(255, int(255 * ((v / 255) ** 0.8) * 2.2)))
    rgb = logo.convert("RGB").point(lambda v: int(v * 0.88))
    rgb.paste(Image.new("RGB", rgb.size, (255, 225, 170)), (0, 0), edge)
    out = rgb.convert("RGBA")
    out.putalpha(a)
    return out


def eclipse_frame_border(img: Image.Image, radius: int = 36):
    """The card's own frame: a glowing gold edge, a black band, a thin gold line and gold corner brackets."""
    w, h = img.size
    k = h / 600.0
    glow = _layer(img.size)
    ImageDraw.Draw(glow).rounded_rectangle(
        [6 * k, 6 * k, w - 7 * k, h - 7 * k], radius=radius, outline=(255, 190, 110, 255), width=max(2, int(14 * k))
    )
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(10 * k)))
    ss = 2
    layer = _layer(img.size, ss)
    d = ImageDraw.Draw(layer)
    band = max(2, int(10 * k))
    d.rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=radius * ss, outline=(6, 6, 9, 255), width=band * ss)
    d.rounded_rectangle(
        [band * ss, band * ss, (w - 1 - band) * ss, (h - 1 - band) * ss],
        radius=max(2, radius - 8) * ss,
        outline=ECLIPSE_GOLD + (255,),
        width=max(1, int(2 * k * ss)),
    )
    inset = 26 * k
    for sx in (0, 1):
        for sy in (0, 1):
            x = inset if sx == 0 else w - inset
            y = inset if sy == 0 else h - inset
            dx, dy = (1 if sx == 0 else -1), (1 if sy == 0 else -1)
            d.line(
                [(x * ss, (y + dy * 60 * k) * ss), (x * ss, y * ss), ((x + dx * 60 * k) * ss, y * ss)],
                fill=ECLIPSE_GOLD + (235,),
                width=max(1, int(3 * k * ss)),
            )
            d.line(
                [((x + dx * 9 * k) * ss, (y + dy * 50 * k) * ss), ((x + dx * 9 * k) * ss, (y + dy * 9 * k) * ss), ((x + dx * 50 * k) * ss, (y + dy * 9 * k) * ss)],
                fill=ECLIPSE_WHITE + (120,),
                width=ss,
            )
            _diamond(d, x * ss, y * ss, 9 * k * ss, ECLIPSE_WHITE + (255,))
            _diamond(d, x * ss, y * ss, 5 * k * ss, (10, 8, 14, 255))
            _diamond(d, (x + dx * 66 * k) * ss, y * ss, 4 * k * ss, ECLIPSE_GOLD + (255,))
            _diamond(d, x * ss, (y + dy * 66 * k) * ss, 4 * k * ss, ECLIPSE_GOLD + (255,))
    img.alpha_composite(layer.resize(img.size, Image.Resampling.LANCZOS))


def eclipse_tile(data: bytes, size, radius: int = 36) -> Image.Image:
    """The full Eclipse card for a spawn: corona, black disc, dial, moon phases (wide cards only), the club and a flare."""
    w, h = size
    k = h / 600.0
    wide = w >= h * 1.3
    r_disc = min(212 * k, w * 0.36)
    cx, cy = w / 2, h / 2
    img = eclipse_corona(size, cx, cy, r_disc)
    eclipse_disc(img, cx, cy, r_disc)
    img.alpha_composite(eclipse_ticks(size, cx, cy, r_disc))
    if wide:
        img.alpha_composite(eclipse_wings(size, cx, cy, r_disc))
    try:
        with Image.open(io.BytesIO(data)) as source:
            logo = eclipse_fit_logo(source, r_disc)
        img.alpha_composite(logo, (int(cx - logo.width / 2), int(cy - logo.height / 2)))
    except Exception:
        log.exception("Could not draw an eclipse club image")
    a = math.radians(-40)
    fx, fy = cx + r_disc * math.cos(a), cy + r_disc * math.sin(a)
    img.alpha_composite(eclipse_ghosts(size, fx, fy, cx, cy, k))
    eclipse_flare(img, fx, fy, 130 * k)
    eclipse_frame_border(img, radius)
    return img


def eclipse_orbits(size, cx, cy, radius, ss: int = 3) -> Image.Image:
    """Two thin gold orbit rings round the club (the outer one dashed) with small glowing dots on them, and four
    diamond markers on the dial ring."""
    w, h = size
    k = max(0.5, radius / 75.0)
    layer = _layer(size, ss)
    d = ImageDraw.Draw(layer)
    for mult, alpha, dashed in ((1.34, 70, False), (1.62, 55, True)):
        r = radius * mult
        box = [(cx - r) * ss, (cy - r) * ss, (cx + r) * ss, (cy + r) * ss]
        if dashed:
            for angle in range(0, 360, 6):
                d.arc(box, angle, angle + 3, fill=ECLIPSE_GOLD + (alpha,), width=ss)
        else:
            d.ellipse(box, outline=ECLIPSE_GOLD + (alpha,), width=ss)
    for mult, angle in ((1.34, 200), (1.34, 330), (1.62, 115), (1.62, 20), (1.62, 260)):
        r = radius * mult
        x, y = cx + r * math.cos(math.radians(angle)), cy + r * math.sin(math.radians(angle))
        dot, ring = 2.4 * k, 5 * k
        d.ellipse([(x - dot) * ss, (y - dot) * ss, (x + dot) * ss, (y + dot) * ss], fill=ECLIPSE_WHITE + (240,))
        d.ellipse([(x - ring) * ss, (y - ring) * ss, (x + ring) * ss, (y + ring) * ss], outline=ECLIPSE_GOLD + (110,), width=max(1, ss // 2))
    r = radius * 1.12
    for angle in (0, 90, 180, 270):
        x, y = cx + r * math.cos(math.radians(angle - 90)), cy + r * math.sin(math.radians(angle - 90))
        _diamond(d, x * ss, y * ss, 4.2 * k * ss, ECLIPSE_WHITE + (255,))
        _diamond(d, x * ss, y * ss, 2.2 * k * ss, (10, 8, 14, 255))
    return layer.resize(size, Image.Resampling.LANCZOS)


def eclipse_crest(size, y: float, k: float, ss: int = 3) -> Image.Image:
    """A small gold ornament at the top centre: a diamond with two lines that fade out."""
    w, h = size
    layer = _layer(size, ss)
    d = ImageDraw.Draw(layer)
    cx = w / 2
    steps = 40
    for sgn in (-1, 1):
        for step in range(steps):
            t = step / steps
            xa, xb = cx + sgn * (8 + t * 46) * k, cx + sgn * (8 + (t + 1 / steps) * 46) * k
            d.line([(xa * ss, y * ss), (xb * ss, y * ss)], fill=ECLIPSE_GOLD + (int(230 * (1 - t) ** 0.7),), width=ss)
        _diamond(d, (cx + sgn * 58 * k) * ss, y * ss, 2.4 * k * ss, ECLIPSE_GOLD + (150,))
    _diamond(d, cx * ss, y * ss, 6 * k * ss, ECLIPSE_WHITE + (255,))
    _diamond(d, cx * ss, y * ss, 3.2 * k * ss, (10, 8, 14, 255))
    return layer.resize(size, Image.Resampling.LANCZOS)


def eclipse_vignette(img: Image.Image, strength: float = 0.55):
    """Darken the edges and corners so the middle stands out."""
    shade = Image.radial_gradient("L").resize(img.size).point(lambda v: int(max(0, v - 110) * strength * 1.6))
    img.paste((0, 0, 0, 255), (0, 0), shade)


def eclipse_background(
    size, logo_radius: float | None = None, cy: float | None = None, border_radius: int | None = None
) -> Image.Image:
    """The Eclipse backdrop (no club) for gallery and showcase slots: corona, glow and moon, orbit rings, dial ring,
    a diamond-ring flare with lens ghosts and a crest. `border_radius` also draws the card's gold frame and corner brackets."""
    w, h = size
    cx = w / 2
    cy = h / 2 if cy is None else cy
    r_disc = (logo_radius if logo_radius else min(w, h) * 0.36) * 0.97
    k = r_disc / 212.0
    img = eclipse_corona(size, cx, cy, r_disc, seed=5)
    eclipse_disc(img, cx, cy, r_disc)
    eclipse_vignette(img)
    img.alpha_composite(eclipse_orbits(size, cx, cy, r_disc))
    img.alpha_composite(eclipse_ticks(size, cx, cy, r_disc))
    img.alpha_composite(eclipse_crest(size, 17 * r_disc / 75.0, r_disc / 75.0))
    a = math.radians(-40)
    fx, fy = cx + r_disc * math.cos(a), cy + r_disc * math.sin(a)
    img.alpha_composite(eclipse_ghosts(size, fx, fy, cx, cy, k))
    eclipse_flare(img, fx, fy, 130 * k)
    if border_radius is not None:
        eclipse_frame_border(img, border_radius)
    return img


def _frame_edge_points(x0, y0, x1, y1, r, step):
    """Points (x, y, outward normal) every `step` px around a rounded rectangle."""
    pieces = [
        ("line", (x0 + r, y0), (x1 - r, y0), (0, -1)),
        ("arc", (x1 - r, y0 + r), -90, 0),
        ("line", (x1, y0 + r), (x1, y1 - r), (1, 0)),
        ("arc", (x1 - r, y1 - r), 0, 90),
        ("line", (x1 - r, y1), (x0 + r, y1), (0, 1)),
        ("arc", (x0 + r, y1 - r), 90, 180),
        ("line", (x0, y1 - r), (x0, y0 + r), (-1, 0)),
        ("arc", (x0 + r, y0 + r), 180, 270),
    ]
    out, carry = [], 0.0
    for piece in pieces:
        if piece[0] == "line":
            (ax, ay), (bx, by), normal = piece[1], piece[2], piece[3]
            length = math.hypot(bx - ax, by - ay)
            t = carry
            while t < length:
                out.append((ax + (bx - ax) * t / length, ay + (by - ay) * t / length, normal[0], normal[1]))
                t += step
            carry = t - length
        else:
            (ccx, ccy), a0, a1 = piece[1], piece[2], piece[3]
            length = r * math.radians(a1 - a0)
            t = carry
            while t < length:
                a = math.radians(a0) + t / r
                out.append((ccx + r * math.cos(a), ccy + r * math.sin(a), math.cos(a), math.sin(a)))
                t += step
            carry = t - length
    return out


def draw_eclipse_frame(canvas, box, radius: int = 28):
    """Eclipse showcase frame: a black dial band with tick marks, a glowing gold edge, an eclipse medallion on top,
    gold diamonds on the corners and a diamond-ring flare."""
    x0, y0, x1, y1 = (int(v) for v in box)
    pad, ss = 44, 3
    rx, ry = x0 - pad, y0 - pad
    lw, lh = (x1 - x0) + 2 * pad, (y1 - y0) + 2 * pad
    local = canvas.crop((rx, ry, rx + lw, ry + lh)).convert("RGBA")
    bx0, by0, bx1, by1 = pad, pad, pad + (x1 - x0), pad + (y1 - y0)

    glow = _layer((lw, lh))
    gd = ImageDraw.Draw(glow)
    for grow, width, colour in (
        (20, 14, (255, 130, 40, 200)),
        (14, 10, (255, 170, 80, 230)),
        (10, 6, (255, 215, 150, 255)),
        (-4, 8, (255, 170, 80, 150)),
    ):
        gd.rounded_rectangle(
            [bx0 - grow, by0 - grow, bx1 + grow, by1 + grow], radius=radius + grow, outline=colour, width=width
        )
    local.alpha_composite(glow.filter(ImageFilter.GaussianBlur(8)))

    layer = _layer((lw, lh), ss)
    d = ImageDraw.Draw(layer)

    def ring(grow, width, fill):
        d.rounded_rectangle(
            [(bx0 - grow) * ss, (by0 - grow) * ss, (bx1 + grow) * ss, (by1 + grow) * ss],
            radius=(radius + grow) * ss,
            outline=fill,
            width=max(1, int(width * ss)),
        )

    ring(13, 13, (5, 5, 9, 255))
    ring(1, 2, ECLIPSE_GOLD + (255,))
    ring(13, 1.5, ECLIPSE_WHITE + (255,))
    ring(11, 1, ECLIPSE_GOLD + (150,))
    for px, py, nx, ny in _frame_edge_points(bx0 - 1, by0 - 1, bx1 + 1, by1 + 1, radius + 1, 9):
        major = int((px + py) / 9) % 5 == 0
        length = 6 if major else 3
        sx, sy = px + nx * 3.5, py + ny * 3.5
        d.line(
            [(sx * ss, sy * ss), ((sx + nx * length) * ss, (sy + ny * length) * ss)],
            fill=ECLIPSE_GOLD + ((255 if major else 170),),
            width=ss * (2 if major else 1),
        )
    for cx_, cy_, sx_, sy_ in ((bx0, by0, -1, -1), (bx1, by0, 1, -1), (bx0, by1, -1, 1), (bx1, by1, 1, 1)):
        reach = (radius + 7) * 0.7071
        px, py = cx_ - sx_ * radius + sx_ * reach, cy_ - sy_ * radius + sy_ * reach
        _diamond(d, px * ss, py * ss, 8 * ss, ECLIPSE_WHITE + (255,))
        _diamond(d, px * ss, py * ss, 4.5 * ss, (8, 6, 12, 255))
        _diamond(d, px * ss, py * ss, 2 * ss, ECLIPSE_GOLD + (255,))
    mx, my = (bx0 + bx1) / 2, by0 - 6
    for rr, colour in ((17, ECLIPSE_GOLD + (255,)), (14, (6, 5, 10, 255)), (12, ECLIPSE_WHITE + (255,)), (10.5, (6, 5, 10, 255))):
        d.ellipse([(mx - rr) * ss, (my - rr) * ss, (mx + rr) * ss, (my + rr) * ss], fill=colour)
    for i in range(16):
        a = i * math.pi / 8
        r0, r1 = 19, (26 if i % 2 == 0 else 23)
        d.line(
            [((mx + r0 * math.cos(a)) * ss, (my + r0 * math.sin(a)) * ss), ((mx + r1 * math.cos(a)) * ss, (my + r1 * math.sin(a)) * ss)],
            fill=ECLIPSE_GOLD + (255,),
            width=ss,
        )
    local.alpha_composite(layer.resize((lw, lh), Image.Resampling.LANCZOS))
    reach = (radius + 7) * 0.7071
    eclipse_flare(local, (bx1 - radius) + reach, (by0 + radius) - reach, 38)
    canvas.paste(local.convert(canvas.mode), (rx, ry))


def make_background(size, kind: str) -> Image.Image:
    w, h = size
    if kind == "shiny":
        dark = Image.new("RGB", size, (16, 24, 52))
        ice = ImageOps.colorize(diagonal(size), black=(22, 70, 140), white=(150, 228, 255))
        background = Image.blend(dark, ice, 0.55)
        return Image.blend(background, rainbow(size, saturation=130, value=235, span=215), 0.14).convert("RGBA")
    if kind == "prismatic":
        return Image.blend(Image.new("RGB", size, (26, 26, 40)), prism_stripes(size), 0.9).convert("RGBA")
    if kind == "cosmic":
        return cosmic_background(size)
    if kind == "eclipse":
        return eclipse_background(size).convert("RGBA")
    if kind == "supernova":
        return load_sibling("supernova_art").background(size).convert("RGBA")
    if kind == "darkvoid":
        return load_sibling("darkvoid_art").background(size).convert("RGBA")
    top, bottom = KIND_COLORS.get(kind, KIND_COLORS["normal"])
    gradient = Image.linear_gradient("L").resize((w, h))
    return ImageOps.colorize(gradient, black=top, white=bottom).convert("RGBA")


@functools.lru_cache(maxsize=16)
def slot_art(tier: str, w: int, h: int, radius: int, logo_box=None, logo_cy=None, border: bool = False) -> Image.Image:
    """A rounded tier background for gallery slots and showcase slots (cached, never change it).
    `border` adds the Eclipse card's own gold frame and corner brackets (the gallery wants them, the showcase has its own frame)."""
    if tier == "eclipse":
        art = eclipse_background((w, h), min(logo_box) / 2 if logo_box else None, logo_cy, radius if border else None).convert("RGBA")
    elif tier == "supernova":
        art = load_sibling("supernova_art").background((w, h), logo_box, logo_cy, radius if border else None).convert("RGBA")
    elif tier == "darkvoid":
        art = load_sibling("darkvoid_art").background((w, h), logo_box, logo_cy, radius if border else None).convert("RGBA")
    else:
        art = make_background((w, h), tier)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    art.putalpha(mask)
    if tier in ("prismatic", "cosmic", "eclipse", "supernova", "darkvoid"):
        try:
            art = load_sibling("shiny").brighten(art, tier)  # a tiny bit brighter, so it is easier to tell from the plain slots
        except Exception:
            log.exception("Could not brighten the %s slot", tier)
    return art


def make_tile(data: bytes, size, kind: str, tier: str, radius: int = 28, blur: float = 0) -> Image.Image:
    w, h = size
    if tier == "eclipse":
        tile = eclipse_tile(data, size, radius)  # the rarest tier has its own full card
        if blur:
            tile = tile.filter(ImageFilter.GaussianBlur(blur))
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
        tile.putalpha(mask)
        return tile
    if tier == "darkvoid":
        tile = load_sibling("darkvoid_art").tile(data, size, radius)  # Dark Void has its own full card
        if blur:
            tile = tile.filter(ImageFilter.GaussianBlur(blur))
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
        tile.putalpha(mask)
        return tile
    if tier == "supernova":
        tile = load_sibling("supernova_art").tile(data, size, radius)  # the rarest tier has its own full card
        if blur:
            tile = tile.filter(ImageFilter.GaussianBlur(blur))
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
        tile.putalpha(mask)
        return tile
    tile = make_background(size, kind)
    try:
        with Image.open(io.BytesIO(data)) as source:
            logo = ImageOps.contain(source.convert("RGBA"), (int(w * 0.84), int(h * 0.84)))
        pos = ((w - logo.width) // 2, (h - logo.height) // 2)
        if tier != "normal":
            logo = apply_tier(logo, tier)
            add_glow(tile, logo, pos, TIER_GLOW[tier], max(6, w // 45), TIER_GLOW_STRENGTH[tier])
        tile.paste(logo, pos, logo)
    except Exception:
        log.exception("Could not draw a club image")
    if tier != "normal":
        add_sparkles(
            ImageDraw.Draw(tile, "RGBA"),
            (w * 0.05, h * 0.05, w * 0.95, h * 0.95),
            8,
            max(6, w // 70),
            max(12, w // 24),
            TIER_SPARKS[tier],
        )
    if blur:
        tile = tile.filter(ImageFilter.GaussianBlur(blur))
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    tile.putalpha(mask)
    return tile


def build_spawn_image(data: bytes, kind: str, tier: str, blur: float = 0) -> bytes:
    tile = make_tile(data, (900, 600), kind, tier, radius=36, blur=blur)
    out = io.BytesIO()
    tile.save(out, format="PNG")
    return out.getvalue()


def logo_colours(data: bytes) -> list:
    """The main colours of a logo: [((r, g, b), share), ...], biggest first (at most PALETTE_MAX_COLOURS).

    Only transparent PNG pixels are skipped. Pixels at the edge between two colours are ignored, so the blended in-between colours
    don't show up as muddy extra colours."""
    logo = Image.open(io.BytesIO(data)).convert("RGBA")
    logo.thumbnail((160, 160), Image.NEAREST)  # NEAREST keeps the real colours (no blending)
    width, height = logo.size
    px = logo.load()

    def count(strict: bool):
        buckets: dict = {}
        total = 0
        for y in range(height):
            for x in range(width):
                r, g, b, a = px[x, y]
                if a < 200:
                    continue
                if strict:
                    flat = True
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        nx, ny = x + dx, y + dy
                        if 0 <= nx < width and 0 <= ny < height:
                            r2, g2, b2, a2 = px[nx, ny]
                            if a2 < 200 or max(abs(r - r2), abs(g - g2), abs(b - b2)) > 14:
                                flat = False
                                break
                    if not flat:
                        continue
                n, sr, sg, sb = buckets.get((r >> 5, g >> 5, b >> 5), (0, 0, 0, 0))
                buckets[(r >> 5, g >> 5, b >> 5)] = (n + 1, sr + r, sg + g, sb + b)
                total += 1
        return buckets, total

    def merge(buckets: dict, total: int) -> list:
        groups: list = []  # [pixels, sum r, sum g, sum b]
        for n, sr, sg, sb in sorted(buckets.values(), reverse=True):
            mean = (sr / n, sg / n, sb / n)
            for group in groups:
                other = (group[1] / group[0], group[2] / group[0], group[3] / group[0])
                if math.dist(mean, other) < 40:  # nearly the same colour: one slice
                    group[0] += n
                    group[1] += sr
                    group[2] += sg
                    group[3] += sb
                    break
            else:
                groups.append([n, sr, sg, sb])
        groups.sort(reverse=True)
        found = [((round(g[1] / g[0]), round(g[2] / g[0]), round(g[3] / g[0])), g[0] / total) for g in groups if g[0] / total >= PALETTE_MIN_SHARE]
        return found[:PALETTE_MAX_COLOURS]

    buckets, total = count(True)
    found = merge(buckets, total) if total >= 50 else []
    if len(found) < 2:  # a very small or very flat logo: look at every pixel instead
        buckets, total = count(False)
        if total:
            found = merge(buckets, total)
    return found or [((128, 128, 128), 1.0)]


def palette_weights(colours: list) -> list:
    """How big each slice of the pie is: the square root of the colour's share (so small colours stay visible), at least PALETTE_MIN_SLICE."""
    weights = [max(share, 0.0) ** 0.5 for _, share in colours]
    total = sum(weights) or 1.0
    weights = [max(w / total, PALETTE_MIN_SLICE) for w in weights]
    total = sum(weights)
    return [w / total for w in weights]


def build_palette_image(data: bytes) -> bytes:
    """A pie chart of the logo's main colours (biggest slice first, from 12 o'clock clockwise) on a dark card, 900 x 600."""
    colours = logo_colours(data)
    weights = palette_weights(colours)
    width, height, scale, size = 900, 600, 3, 500
    card = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(card).rounded_rectangle([0, 0, width - 1, height - 1], radius=36, fill=(24, 25, 28, 255), outline=(70, 72, 80, 255), width=3)
    big = Image.new("RGBA", (size * scale, size * scale), (0, 0, 0, 0))
    pen = ImageDraw.Draw(big)
    box = [4 * scale, 4 * scale, (size - 4) * scale, (size - 4) * scale]
    if len(colours) == 1:
        pen.ellipse(box, fill=colours[0][0] + (255,))
    else:
        angle = -90.0
        for (rgb, _), weight in zip(colours, weights):
            pen.pieslice(box, angle, angle + 360.0 * weight, fill=rgb + (255,))
            angle += 360.0 * weight
        centre = size * scale / 2
        angle = -90.0
        for weight in weights:  # thin gaps between the slices
            rad = math.radians(angle)
            pen.line([(centre, centre), (centre + math.cos(rad) * size * scale, centre + math.sin(rad) * size * scale)], fill=(24, 25, 28, 255), width=3 * scale)
            angle += 360.0 * weight
    mask = Image.new("L", big.size, 0)
    ImageDraw.Draw(mask).ellipse(box, fill=255)
    pie = Image.new("RGBA", big.size, (0, 0, 0, 0))
    pie.paste(big, (0, 0), mask)
    ImageDraw.Draw(pie).ellipse(box, outline=(255, 255, 255, 255), width=2 * scale)
    pie = pie.resize((size, size), Image.LANCZOS)
    card.paste(pie, ((width - size) // 2, (height - size) // 2), pie)
    out = io.BytesIO()
    card.save(out, format="PNG")
    return out.getvalue()


# ---------------------------------------------------------------------------
# /guess: the piece, silhouette, zoom and scramble pictures
# ---------------------------------------------------------------------------


def _round_card(width: int = 900, height: int = 600, bg=(24, 25, 28, 255)) -> Image.Image:
    card = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(card).rounded_rectangle([0, 0, width - 1, height - 1], radius=36, fill=bg, outline=(70, 72, 80, 255), width=3)
    return card


def _png_bytes(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _convex_hull(points: list) -> list:
    points = sorted(set(points))
    if len(points) <= 2:
        return points

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list = []
    for p in points:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list = []
    for p in reversed(points):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def logo_solidity(data: bytes) -> float:
    """How much of its convex hull the logo's outline fills (1.0 = a plain blob like a circle or a shield, lower = a distinctive shape)."""
    logo = fit_logo(data, 96, 96)
    alpha = logo.getchannel("A").point(lambda v: 255 if v > 40 else 0)
    width, height = alpha.size
    px = alpha.load()
    area = 0
    points = []
    for y in range(height):
        row = [x for x in range(width) if px[x, y]]
        area += len(row)
        if row:
            points.append((row[0], y))
            points.append((row[-1] + 1, y))
    for x in range(width):
        col = [y for y in range(height) if px[x, y]]
        if col:
            points.append((x, col[0]))
            points.append((x, col[-1] + 1))
    hull = _convex_hull(points)
    if len(hull) < 3 or area == 0:
        return 1.0
    hull_area = abs(sum(hull[i][0] * hull[(i + 1) % len(hull)][1] - hull[(i + 1) % len(hull)][0] * hull[i][1] for i in range(len(hull)))) / 2
    return min(1.0, area / hull_area) if hull_area else 1.0


def build_silhouette_image(data: bytes) -> bytes:
    """The logo as one solid dark shape on a light card, 900 x 600."""
    logo = fit_logo(data, 640, 480)
    mask = logo.getchannel("A").point(lambda v: 255 if v > 60 else 0)
    shape = Image.new("RGBA", logo.size, (0, 0, 0, 0))
    shape.paste((14, 15, 18, 255), mask=mask)
    card = _round_card(bg=(226, 228, 234, 255))
    card.alpha_composite(shape, ((900 - shape.width) // 2, (600 - shape.height) // 2))
    return _png_bytes(card)


def build_piece_image(data: bytes, rng=None) -> bytes:
    """One of the 16 puzzle squares of the logo (never an empty one), enlarged on a grey card, 900 x 600."""
    rng = rng or random
    logo = fit_logo(data, 1200, 1200)
    fills = puzzle_fills(logo)
    usable = [index for index, fill in enumerate(fills) if fill >= PUZZLE_MIN_FILL]
    strong = [index for index in usable if fills[index] >= PUZZLE_FIRST_FILL] or usable or list(range(len(fills)))
    index = rng.choice(strong)
    piece = logo.crop(puzzle_box(logo.size, index))
    scale = min(520 / max(1, piece.width), 520 / max(1, piece.height))
    piece = piece.resize((max(1, round(piece.width * scale)), max(1, round(piece.height * scale))), Image.LANCZOS)
    card = _round_card(bg=PUZZLE_BG + (255,))
    card.alpha_composite(piece, ((900 - piece.width) // 2, (600 - piece.height) // 2))
    return _png_bytes(card)


def _zoom_focus(canvas: Image.Image, window: tuple, alpha: Image.Image | None = None) -> tuple:
    """The centre (in canvas pixels) of the busiest window of this size, so the first zoomed picture shows real detail.
    Windows that are mostly empty background do not count."""
    small_w, small_h = 90, 60
    rgb = canvas.convert("RGB").resize((small_w, small_h), Image.BILINEAR)
    edges = [ImageChops.add(*[c.filter(ImageFilter.FIND_EDGES) for c in rgb.split()[:2]]), rgb.split()[2].filter(ImageFilter.FIND_EDGES)]
    thumb = ImageChops.add(edges[0], edges[1])
    cover = (alpha or Image.new("L", canvas.size, 255)).resize((small_w, small_h), Image.BILINEAR).point(lambda v: 1 if v > 128 else 0)
    px = thumb.load()
    cpx = cover.load()
    ww = max(2, int(small_w / window[0]))
    wh = max(2, int(small_h / window[1]))
    integral = [[0] * (small_w + 1) for _ in range(small_h + 1)]
    area = [[0] * (small_w + 1) for _ in range(small_h + 1)]
    for y in range(small_h):
        run = 0
        run_area = 0
        for x in range(small_w):
            run += px[x, y]
            run_area += cpx[x, y]
            integral[y + 1][x + 1] = integral[y][x + 1] + run
            area[y + 1][x + 1] = area[y][x + 1] + run_area
    best, spot = -1.0, (small_w // 2, small_h // 2)
    for y in range(0, small_h - wh + 1):
        for x in range(0, small_w - ww + 1):
            total = integral[y + wh][x + ww] - integral[y][x + ww] - integral[y + wh][x] + integral[y][x]
            inside = (area[y + wh][x + ww] - area[y][x + ww] - area[y + wh][x] + area[y][x]) / (ww * wh)
            score = total * inside * inside
            if score > best:
                best, spot = score, (x + ww / 2, y + wh / 2)
    return spot[0] / small_w * canvas.width, spot[1] / small_h * canvas.height


def build_zoom_frames(data: bytes) -> list:
    """One 900 x 600 picture for every ZOOM_LEVELS entry, from a close-up of the busiest part of the logo to the whole logo."""
    width, height, factor = 900, 600, 3
    big = Image.new("RGB", (width * factor, height * factor), (24, 25, 28))
    logo = fit_logo(data, 780 * factor, 520 * factor)
    big.paste(logo, ((big.width - logo.width) // 2, (big.height - logo.height) // 2), logo)
    shape = Image.new("L", big.size, 0)
    shape.paste(logo.getchannel("A"), ((big.width - logo.width) // 2, (big.height - logo.height) // 2))
    cx, cy = _zoom_focus(big, (ZOOM_LEVELS[0], ZOOM_LEVELS[0]), shape)
    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, width - 1, height - 1], radius=36, fill=255)
    frames = []
    for zoom in ZOOM_LEVELS:
        cw, ch = big.width / zoom, big.height / zoom
        left = min(max(0.0, cx - cw / 2), big.width - cw)
        top = min(max(0.0, cy - ch / 2), big.height - ch)
        view = big.crop((round(left), round(top), round(left + cw), round(top + ch))).resize((width, height), Image.LANCZOS)
        out = view.convert("RGBA")
        out.putalpha(mask)
        frames.append(_png_bytes(out))
    return frames


def scramble_order(count: int, rng=None) -> list:
    """A shuffle of 0..count-1 where no number stays in its place."""
    rng = rng or random
    order = list(range(count))
    for _ in range(200):
        rng.shuffle(order)
        if all(order[i] != i for i in range(count)):
            return order
    return order[1:] + order[:1]


def build_scramble_image(data: bytes, rng=None) -> bytes:
    """The logo cut into SCRAMBLE_GRID x SCRAMBLE_GRID tiles that are shuffled around, 900 x 600."""
    grid = SCRAMBLE_GRID
    logo = fit_logo(data, 800, 520)
    logo = logo.resize((max(grid, logo.width // grid * grid), max(grid, logo.height // grid * grid)), Image.LANCZOS)
    tw, th = logo.width // grid, logo.height // grid
    tiles = [logo.crop((c * tw, r * th, (c + 1) * tw, (r + 1) * th)) for r in range(grid) for c in range(grid)]
    order = scramble_order(len(tiles), rng)
    board = Image.new("RGBA", logo.size, (0, 0, 0, 0))
    for slot, tile_index in enumerate(order):
        board.alpha_composite(tiles[tile_index], ((slot % grid) * tw, (slot // grid) * th))
    card = _round_card()
    ox, oy = (900 - board.width) // 2, (600 - board.height) // 2
    card.alpha_composite(board, (ox, oy))
    pen = ImageDraw.Draw(card)
    for k in range(grid + 1):
        pen.line([(ox + k * tw, oy), (ox + k * tw, oy + grid * th)], fill=(70, 72, 80, 255), width=2)
        pen.line([(ox, oy + k * th), (ox + grid * tw, oy + k * th)], fill=(70, 72, 80, 255), width=2)
    return _png_bytes(card)


def build_twin_image(items) -> bytes:
    count = len(items)
    tile_size = 460 if count <= 2 else 400
    pad, text_height = 30, 80
    width = count * tile_size + (count + 1) * pad
    height = tile_size + text_height + 2 * pad
    sides = side_names(count)
    canvas = Image.new("RGB", (width, height), THEMES["dark"]["bg"])
    draw = ImageDraw.Draw(canvas, "RGBA")
    font = get_font(44)

    for index, (data, kind, tier) in enumerate(items):
        x = pad + index * (tile_size + pad)
        y = pad
        tile = make_tile(data, (tile_size, tile_size), kind, tier)
        canvas.paste(tile, (x, y), tile)

        label = f"{index + 1} - {sides[index]}"
        text_width = draw.textlength(label, font=font)
        draw.text((x + (tile_size - text_width) / 2, y + tile_size + 14), label, font=font, fill=(235, 235, 240))

    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


def frame_ring(canvas, box, grow: int, width: int, fill, radius: int, blur: float = 0):
    x0, y0, x1, y1 = box
    mask = Image.new("L", canvas.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [x0 - grow, y0 - grow, x1 + grow, y1 + grow], radius=radius + grow, outline=255, width=width
    )
    if blur:
        mask = mask.filter(ImageFilter.GaussianBlur(blur))
    source = Image.new("RGB", canvas.size, fill) if isinstance(fill, tuple) else fill
    canvas.paste(source, (0, 0), mask)


_SEIGAIHA: dict = {}


def seigaiha_pattern(size) -> Image.Image:
    """The classic wave-scale pattern (kept for the next time: it only depends on the size)."""
    if size in _SEIGAIHA:
        return _SEIGAIHA[size]
    width, height = size
    pattern = Image.new("RGB", size, (8, 34, 86))
    pd = ImageDraw.Draw(pattern)
    radius = 21
    palette = [(10, 52, 128), (24, 110, 190), (80, 190, 228), (206, 244, 252)]
    rows = int(height / (radius * 0.55)) + 3
    for row in range(rows - 1, -1, -1):
        cy = row * radius * 0.55
        off = radius if row % 2 else 0
        for col in range(-1, int(width / (radius * 2)) + 3):
            cx = col * radius * 2 + off
            for i, rr in enumerate((radius, radius * 0.74, radius * 0.48, radius * 0.22)):
                pd.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=palette[i % 4] if i else (6, 30, 78), outline=(5, 22, 60))
            for i, rr in enumerate((radius * 0.74, radius * 0.48, radius * 0.22)):
                pd.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=palette[(i + 1) % 4], outline=(5, 22, 60))
    if len(_SEIGAIHA) > 6:
        _SEIGAIHA.clear()
    _SEIGAIHA[size] = pattern
    return pattern


def draw_tidebound(canvas, box, radius: int):
    """The Tidebound frame (Derby Clash Odysseys): a band of wave scales with gold pearls in the corners and white pearls on top."""
    x0, y0, x1, y1 = box
    frame_ring(canvas, box, 24, 40, (60, 190, 235), radius, blur=12)
    frame_ring(canvas, box, 28, 28, seigaiha_pattern(canvas.size), radius)
    frame_ring(canvas, box, 28, 3, (6, 24, 70), radius)
    frame_ring(canvas, box, 1, 2, (6, 24, 70), radius)
    frame_ring(canvas, box, 4, 3, (206, 244, 252), radius)
    pen = ImageDraw.Draw(canvas)
    for cx, cy in ((x0 - 2, y0 - 2), (x1 + 2, y0 - 2), (x0 - 2, y1 + 2), (x1 + 2, y1 + 2)):
        pen.ellipse([cx - 13, cy - 13, cx + 13, cy + 13], fill=(255, 226, 130), outline=(110, 74, 10), width=2)
        pen.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=(255, 250, 220))
    for cx in ((x0 + x1) / 2 - 36, (x0 + x1) / 2, (x0 + x1) / 2 + 36):
        pen.ellipse([cx - 8, y0 - 24, cx + 8, y0 - 8], fill=(240, 252, 255), outline=(90, 160, 210), width=2)


def draw_frame(canvas, box, style: str, radius: int = 28):
    """Draw a decorative frame around one showcase slot."""
    if style not in ("eclipse", "supernova", "blossom"):  # the detailed versions (Eclipse, Supernova and Cherry blossom keep their own drawings)
        try:
            if load_sibling("frames_hd").draw(canvas, box, style, radius):
                return
        except Exception:
            log.exception("Could not draw the detailed %s frame, using the simple one", style)
    if style in FRAME_COLORS:
        body, light, dark = FRAME_COLORS[style]
        width = 12
        frame_ring(canvas, box, width, width, body, radius)
        frame_ring(canvas, box, width - 3, 3, light, radius)
        frame_ring(canvas, box, 1, 2, dark, radius)
    elif style == "neon":
        frame_ring(canvas, box, 5, 8, (0, 230, 255), radius, blur=9)
        frame_ring(canvas, box, 5, 8, (0, 230, 255), radius, blur=9)
        frame_ring(canvas, box, 4, 3, (225, 255, 255), radius)
    elif style == "shiny":
        ice = ImageOps.colorize(diagonal(canvas.size), black=(95, 175, 255), white=(215, 250, 255))
        ice = Image.blend(ice.convert("RGB"), rainbow(canvas.size, 110, 255, 200), 0.18)
        frame_ring(canvas, box, 12, 16, (120, 200, 255), radius, blur=7)
        frame_ring(canvas, box, 12, 12, ice, radius)
        frame_ring(canvas, box, 1, 2, (255, 255, 255), radius)
    elif style == "legacy":
        gold = ImageOps.colorize(diagonal(canvas.size), black=(150, 100, 14), white=(255, 232, 140))
        frame_ring(canvas, box, 12, 16, (255, 200, 60), radius, blur=7)
        frame_ring(canvas, box, 12, 12, gold, radius)
        frame_ring(canvas, box, 1, 2, (96, 66, 8), radius)
        x0, y0, x1, y1 = box
        stars = ImageDraw.Draw(canvas)
        for cx, cy in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
            draw_star(stars, cx, cy, 17, (96, 66, 8))
            draw_star(stars, cx, cy, 13, (255, 215, 80))
    elif style == "prismatic":
        frame_ring(canvas, box, 12, 12, rainbow(canvas.size, 170, 255, 255), radius)
        frame_ring(canvas, box, 1, 2, (255, 255, 255), radius)
    elif style == "cosmic":
        gradient = ImageOps.colorize(diagonal(canvas.size), black=(130, 80, 255), white=(60, 220, 255))
        frame_ring(canvas, box, 12, 18, (150, 120, 255), radius, blur=8)
        frame_ring(canvas, box, 12, 12, gradient, radius)
        frame_ring(canvas, box, 1, 2, (235, 245, 255), radius)
    elif style == "eclipse":
        draw_eclipse_frame(canvas, box, radius)
    elif style == "supernova":
        load_sibling("supernova_art").draw_frame(canvas, box, radius)
    else:
        draw_special_frame(canvas, box, style, radius)


def draw_leaf(draw, cx, cy, angle, size, fill, edge):
    points = []
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    for degrees in range(0, 360, 20):
        x = math.cos(math.radians(degrees)) * size
        y = math.sin(math.radians(degrees)) * size * 0.42
        points.append((cx + x * cos_a - y * sin_a, cy + x * sin_a + y * cos_a))
    draw.polygon(points, fill=fill, outline=edge)


def draw_gem(draw, cx, cy, r, fill, edge, shine=(255, 255, 255)):
    """A small diamond-shaped gem."""
    draw.polygon([(cx, cy - r), (cx + r * 0.8, cy), (cx, cy + r), (cx - r * 0.8, cy)], fill=fill, outline=edge)
    draw.polygon([(cx, cy - r), (cx + r * 0.8, cy), (cx, cy)], fill=shine)


def stripe_image(size, a, b, band: int = 26):
    """Vertical bands of two colours, like a mown pitch."""
    image = Image.new("RGB", size, a)
    pen = ImageDraw.Draw(image)
    for x in range(0, size[0], band * 2):
        pen.rectangle([x + band, 0, x + band * 2 - 1, size[1]], fill=b)
    return image


FLAME_PERIOD = 96  # distance between two tips of the Hot streak flame


def flame_outline(box, radius: int, base: float, amp: float, seed: float = 0.0):
    """A smooth wavy outline around a rounded rectangle, like a single flame licking up the sides and top."""
    x0, y0, x1, y1 = box
    X0, Y0, X1, Y1 = x0 - base, y0 - base, x1 + base, y1 + base
    r = radius + base
    path = []

    def line(ax, ay, bx, by, nx, ny):
        length = math.hypot(bx - ax, by - ay)
        steps = max(1, int(length / 2))
        for step in range(steps):
            t = step / steps
            path.append((ax + (bx - ax) * t, ay + (by - ay) * t, nx, ny))

    def arc(cx, cy, start, end):
        steps = max(1, int(r * math.radians(end - start) / 2))
        for step in range(steps):
            angle = math.radians(start + (end - start) * step / steps)
            path.append((cx + r * math.cos(angle), cy + r * math.sin(angle), math.cos(angle), math.sin(angle)))

    line(X0 + r, Y0, X1 - r, Y0, 0, -1)
    arc(X1 - r, Y0 + r, -90, 0)
    line(X1, Y0 + r, X1, Y1 - r, 1, 0)
    arc(X1 - r, Y1 - r, 0, 90)
    line(X1 - r, Y1, X0 + r, Y1, 0, 1)
    arc(X0 + r, Y1 - r, 90, 180)
    line(X0, Y1 - r, X0, Y0 + r, -1, 0)
    arc(X0 + r, Y0 + r, 180, 270)

    points = []
    travelled = 0.0
    previous = None
    for index, (x, y, nx, ny) in enumerate(path):
        if previous is not None:
            travelled += math.hypot(x - previous[0], y - previous[1])
        previous = (x, y)
        # Each tongue rises smoothly from the frame, curls forward at the tip and dips back down, so the
        # whole thing reads as one flame running round the frame. Heights are almost the same everywhere.
        position = travelled / FLAME_PERIOD
        phase = (position + seed) % 1.0
        height = math.sin(math.pi * phase ** 0.85) ** 1.25
        height *= 1 + 0.05 * math.sin(int(position + seed) * 2.3)
        fade = 1.0 if ny <= 0 else max(0.0, 1 - 1.6 * ny)  # lower at the bottom so it stays clear of the name
        reach = amp * height * fade
        # push the tip along the direction of travel (the tangent) to make it curl
        tx, ty = -ny, nx
        curl = amp * 0.62 * height ** 2.2 * fade
        points.append((x + nx * reach + tx * curl, y + ny * reach + ty * curl))
    return points


def glass_path(box, grow: int, radius: int, step: int = 6):
    """Points along a rounded rectangle round `box`, `grow` pixels outside it."""
    x0, y0, x1, y1 = box[0] - grow, box[1] - grow, box[2] + grow, box[3] + grow
    r = radius + grow
    pts = []

    def arc(cx, cy, a0, a1):
        n = max(4, int(r * abs(a1 - a0) / step))
        for k in range(n + 1):
            a = a0 + (a1 - a0) * k / n
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))

    pts.append((x0 + r, y0))
    pts.append((x1 - r, y0))
    arc(x1 - r, y0 + r, -math.pi / 2, 0)
    pts.append((x1, y1 - r))
    arc(x1 - r, y1 - r, 0, math.pi / 2)
    pts.append((x0 + r, y1))
    arc(x0 + r, y1 - r, math.pi / 2, math.pi)
    pts.append((x0, y0 + r))
    arc(x0 + r, y0 + r, math.pi, 3 * math.pi / 2)
    return pts


def glass_points(paths, count: int, rng, jitter: float, wobble: float):
    """The same spots along every path (plus a little wobble), so shards line up from one ring to the next."""
    spots = sorted((index + rng.uniform(-jitter, jitter)) / count for index in range(count))
    rings = []
    for pts in paths:
        lengths = [0.0]
        for a, b in zip(pts, pts[1:] + pts[:1]):
            lengths.append(lengths[-1] + math.dist(a, b))
        total = lengths[-1]
        ring = []
        for spot in spots:
            target = ((spot + rng.uniform(-wobble, wobble) / count) % 1.0) * total
            k = 0
            while k < len(lengths) - 2 and lengths[k + 1] < target:
                k += 1
            fraction = (target - lengths[k]) / max(1e-6, lengths[k + 1] - lengths[k])
            a, b = pts[k], pts[(k + 1) % len(pts)]
            ring.append((a[0] + (b[0] - a[0]) * fraction, a[1] + (b[1] - a[1]) * fraction))
        rings.append(ring)
    return rings



def frame_samples(box, grow: int, radius: int, spacing: float):
    """(x, y, outward angle) every `spacing` pixels along the rounded rectangle `grow` pixels outside the box."""
    pts = glass_path(box, grow, radius, step=3)
    out, acc, nxt = [], 0.0, 0.0
    for a, b in zip(pts, pts[1:] + pts[:1]):
        d = math.dist(a, b)
        if d == 0:
            continue
        while nxt <= acc + d:
            f = (nxt - acc) / d
            tang = math.atan2(b[1] - a[1], b[0] - a[0])
            out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, tang - math.pi / 2))
            nxt += spacing
        acc += d
    return out


def frame_hsv(h: float, s: float = 1.0, v: float = 1.0):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return int(r * 255), int(g * 255), int(b * 255)


def glow_paste(canvas, layer, blur: float, strength: float = 0.7):
    glow = layer.filter(ImageFilter.GaussianBlur(blur))
    glow.putalpha(glow.getchannel("A").point(lambda v: int(v * strength)))
    canvas.paste(glow, (0, 0), glow)
    canvas.paste(layer, (0, 0), layer)


def draw_petal(pen, cx, cy, ang, length, fill, outline):
    pts = [(k / 12 * length, math.sin(k / 12 * math.pi) ** 0.8 * length * 0.42) for k in range(13)]
    pts += [(px, -py) for px, py in reversed(pts)]
    c, s = math.cos(ang), math.sin(ang)
    pen.polygon([(cx + px * c - py * s, cy + px * s + py * c) for px, py in pts], fill=fill, outline=outline)


def draw_blossom(pen, cx, cy, r, rng):
    rot = rng.uniform(0, 6.28)
    for k in range(5):
        draw_petal(pen, cx, cy, rot + k * 2 * math.pi / 5, r, (255, 190, 205), (235, 120, 150))
    pen.ellipse([cx - r * 0.2, cy - r * 0.2, cx + r * 0.2, cy + r * 0.2], fill=(255, 235, 120))
    for k in range(6):
        a = rot + k * 1.05
        pen.line([(cx, cy), (cx + math.cos(a) * r * 0.55, cy + math.sin(a) * r * 0.55)], fill=(200, 70, 100), width=1)


def draw_pass_frame(canvas, box, style: str, radius: int = 28):
    """The frames you can only get from the club pass: Aurora, Lava, Art deco, Cherry blossom, Frost and Circuit."""
    x0, y0, x1, y1 = box
    if style == "aurora":
        scale = 2
        width, height = canvas.size
        layer = Image.new("RGBA", (width * scale, height * scale), (0, 0, 0, 0))
        pen = ImageDraw.Draw(layer)
        rng = random.Random(4)
        rings = ((16, 8, 5, 0.0, 9, 0.38), (26, 9, 4, 1.7, 8, 0.5), (36, 7, 6, 3.1, 6, 0.74))
        for ring, (grow, amp, freq, phase, line, hue0) in enumerate(rings):
            pts = frame_samples(box, grow, radius, 2.5)
            n = len(pts)
            prev = None
            for k in range(n + 1):
                px, py, ang = pts[k % n]
                t_ = k / n
                off = amp * math.sin(2 * math.pi * freq * t_ + phase) + 3 * math.sin(2 * math.pi * freq * 3 * t_)
                x, y = px + math.cos(ang) * off, py + math.sin(ang) * off
                if prev:
                    colour = frame_hsv(hue0 + 0.13 * math.sin(2 * math.pi * 2 * t_ + ring), 0.72, 1.0)
                    alpha = int(150 + 95 * math.sin(2 * math.pi * 3 * t_ + phase) ** 2)
                    pen.line([(prev[0] * scale, prev[1] * scale), (x * scale, y * scale)], fill=colour + (alpha,), width=int(line * scale))
                prev = (x, y)
        glow = layer.filter(ImageFilter.GaussianBlur(9 * scale)).resize((width, height), Image.LANCZOS)
        crisp = layer.resize((width, height), Image.LANCZOS)
        canvas.paste(glow, (0, 0), glow)
        canvas.paste(crisp, (0, 0), crisp)
        pen = ImageDraw.Draw(canvas)
        pool = frame_samples(box, 40, radius, 7)
        for _ in range(30):
            x, y, _ang = rng.choice(pool)
            r = rng.uniform(1.2, 2.6)
            pen.ellipse([x - r, y - r, x + r, y + r], fill=(235, 255, 245))
        frame_ring(canvas, box, 2, 2, (210, 255, 240), radius)
    elif style == "lava":
        frame_ring(canvas, box, 20, 30, (255, 90, 10), radius, blur=14)
        frame_ring(canvas, box, 18, 18, (34, 27, 29), radius)
        rng = random.Random(8)
        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        pen = ImageDraw.Draw(layer)
        core = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        core_pen = ImageDraw.Draw(core)
        for x, y, ang in frame_samples(box, 1, radius, 24):
            px, py = x, y
            pts = [(px, py)]
            for _step in range(4):
                ang2 = ang + rng.uniform(-0.8, 0.8)
                px += math.cos(ang2) * rng.uniform(4, 6) + math.cos(ang + math.pi / 2) * rng.uniform(-5, 5)
                py += math.sin(ang2) * rng.uniform(4, 6) + math.sin(ang + math.pi / 2) * rng.uniform(-5, 5)
                pts.append((px, py))
            pen.line(pts, fill=(255, 120, 20, 255), width=4, joint="curve")
            core_pen.line(pts, fill=(255, 235, 140, 255), width=1)
        glow_paste(canvas, layer, 4)
        canvas.paste(core, (0, 0), core)
        frame_ring(canvas, box, 1, 2, (255, 140, 30), radius)
        pen = ImageDraw.Draw(canvas)
        pool = frame_samples(box, 40, radius, 5)
        for _ in range(34):
            x, y, _ang = rng.choice(pool)
            r = rng.uniform(0.8, 2.4)
            pen.ellipse([x - r, y - r, x + r, y + r], fill=rng.choice(((255, 170, 50), (255, 110, 20), (255, 220, 120))))
    elif style == "artdeco":
        gold = ImageOps.colorize(diagonal(canvas.size), black=(140, 96, 14), white=(255, 236, 150))
        frame_ring(canvas, box, 24, 26, (255, 200, 70), radius, blur=10)
        frame_ring(canvas, box, 8, 18, (14, 16, 30), radius)
        frame_ring(canvas, box, 8, 4, gold, radius)
        frame_ring(canvas, box, 26, 4, gold, radius)
        frame_ring(canvas, box, 17, 2, gold, radius)
        pen = ImageDraw.Draw(canvas)
        for x, y, ang in frame_samples(box, 17, radius, 22):
            c, s = math.cos(ang), math.sin(ang)
            pen.polygon(
                [(x + c * 5 - s * 4, y + s * 5 + c * 4), (x + c * 7, y + s * 7), (x + c * 5 + s * 4, y + s * 5 - c * 4), (x - c * 4, y - s * 4)],
                fill=(255, 220, 110),
            )
        for cx, cy, a0 in ((x0 - 4, y0 - 4, math.pi), (x1 + 4, y0 - 4, 1.5 * math.pi), (x1 + 4, y1 + 4, 0), (x0 - 4, y1 + 4, 0.5 * math.pi)):
            for k in range(9):
                a = a0 + k * (math.pi / 2) / 8
                pen.line([(cx + math.cos(a) * 12, cy + math.sin(a) * 12), (cx + math.cos(a) * 34, cy + math.sin(a) * 34)], fill=(255, 224, 120), width=2)
            for r in (12, 24, 34):
                pen.arc([cx - r, cy - r, cx + r, cy + r], math.degrees(a0), math.degrees(a0) + 90, fill=(255, 224, 120), width=3)
            pen.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=(14, 16, 30), outline=(255, 224, 120), width=3)
    elif style == "blossom":
        rng = random.Random(21)
        frame_ring(canvas, box, 8, 10, (84, 52, 42), radius)
        frame_ring(canvas, box, 8, 3, (120, 80, 62), radius)
        frame_ring(canvas, box, 12, 4, (60, 38, 32), radius)
        pen = ImageDraw.Draw(canvas)
        for x, y, ang in frame_samples(box, 10, radius, 14):  # twigs: short, so the frame stays in a thin band around the card
            if rng.random() < 0.5:
                length = rng.uniform(6, 12)
                a = ang + rng.uniform(-0.9, 0.9)
                pen.line([(x, y), (x + math.cos(a) * length, y + math.sin(a) * length)], fill=(84, 52, 42), width=3)
        for x, y, ang in frame_samples(box, 9, radius, 40):  # blossoms sit on the branch, smaller than before
            draw_blossom(pen, x + math.cos(ang) * rng.uniform(0, 4), y + math.sin(ang) * rng.uniform(0, 4), rng.uniform(8, 12), rng)
        for x, y, _ang in frame_samples(box, 15, radius, 40):  # a few loose petals just outside it (never inside the card or over the text)
            if rng.random() < 0.6:
                draw_petal(pen, x, y, rng.uniform(0, 6.28), rng.uniform(4, 7), (255, 205, 218), (240, 150, 175))
    elif style == "frost":
        frame_ring(canvas, box, 14, 22, (120, 200, 255), radius, blur=10)
        frame_ring(canvas, box, 12, 12, ImageOps.colorize(diagonal(canvas.size), black=(120, 185, 235), white=(235, 250, 255)), radius)
        frame_ring(canvas, box, 1, 3, (255, 255, 255), radius)
        rng = random.Random(5)
        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        pen = ImageDraw.Draw(layer)
        for x, y, ang in frame_samples(box, 13, radius, 17):
            length = rng.uniform(9, 26)
            w = rng.uniform(3, 6)
            a = ang + rng.uniform(-0.25, 0.25)
            tip = (x + math.cos(a) * length, y + math.sin(a) * length)
            left = (x + math.cos(a + 1.57) * w, y + math.sin(a + 1.57) * w)
            right = (x + math.cos(a - 1.57) * w, y + math.sin(a - 1.57) * w)
            pen.polygon([left, tip, right], fill=(225, 245, 255, 235), outline=(255, 255, 255, 255))
            pen.line([(x, y), tip], fill=(255, 255, 255, 255), width=1)
        glow_paste(canvas, layer, 4, 0.5)
        pen = ImageDraw.Draw(canvas)
        pool = frame_samples(box, 38, radius, 6)
        for _ in range(18):
            x, y, _ang = rng.choice(pool)
            r = rng.uniform(4, 8)
            pen.line([(x - r, y), (x + r, y)], fill=(235, 250, 255), width=1)
            pen.line([(x, y - r), (x, y + r)], fill=(235, 250, 255), width=1)
            pen.ellipse([x - 1.5, y - 1.5, x + 1.5, y + 1.5], fill=(255, 255, 255))
    elif style == "circuit":
        frame_ring(canvas, box, 26, 20, (0, 230, 160), radius, blur=12)
        frame_ring(canvas, box, 8, 28, (8, 24, 22), radius)
        rng = random.Random(13)
        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        pen = ImageDraw.Draw(layer)
        for grow, colour in ((13, (0, 255, 170)), (22, (0, 205, 255)), (30, (0, 255, 170))):
            pts = glass_path(box, grow, radius, step=3)
            n = len(pts)
            k = 0
            while k < n:
                run = rng.randint(14, 60)
                seg = pts[k:k + run + 1]
                if len(seg) > 1 and rng.random() < 0.85:
                    pen.line(seg, fill=colour + (255,), width=3)
                k += run + rng.randint(2, 5)
        for x, y, ang in frame_samples(box, 21, radius, 29):
            if rng.random() < 0.8:
                length = rng.choice((8, 12, 17))
                pen.line([(x - math.cos(ang) * length, y - math.sin(ang) * length), (x + math.cos(ang) * length, y + math.sin(ang) * length)], fill=(0, 255, 190, 255), width=2)
                pen.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(8, 24, 22, 255), outline=(0, 255, 190, 255), width=2)
        glow_paste(canvas, layer, 3, 0.8)


def draw_glove(canvas, cx, cy, size, body, edge, cuff, angle: float = 0.0):
    """A goalkeeper glove (fingers up) centred at cx, cy, turned `angle` degrees anticlockwise."""
    s = int(size)
    layer = Image.new("RGBA", (s * 2, s * 2), (0, 0, 0, 0))
    pen = ImageDraw.Draw(layer)
    c = s
    line = max(2, s // 14)
    # four fingers, then the palm on top so they join up
    for offset, height in ((-0.30, 0.50), (-0.10, 0.62), (0.10, 0.58), (0.30, 0.46)):
        x = c + offset * s
        pen.rounded_rectangle([x - 0.095 * s, c - height * s, x + 0.095 * s, c - 0.05 * s], radius=int(0.09 * s), fill=body, outline=edge, width=line)
    # thumb pointing out to the side
    pen.rounded_rectangle([c - 0.62 * s, c - 0.16 * s, c - 0.30 * s, c + 0.08 * s], radius=int(0.11 * s), fill=body, outline=edge, width=line)
    pen.rounded_rectangle([c - 0.42 * s, c - 0.10 * s, c + 0.42 * s, c + 0.46 * s], radius=int(0.14 * s), fill=body, outline=edge, width=line)
    # finger seams and the strap
    for offset in (-0.20, 0.0, 0.20):
        pen.line([(c + offset * s, c - 0.06 * s), (c + offset * s, c + 0.10 * s)], fill=edge, width=max(1, line // 2))
    pen.rounded_rectangle([c - 0.40 * s, c + 0.34 * s, c + 0.40 * s, c + 0.66 * s], radius=int(0.06 * s), fill=cuff, outline=edge, width=line)
    pen.line([(c - 0.40 * s, c + 0.50 * s), (c + 0.40 * s, c + 0.50 * s)], fill=(255, 255, 255, 230), width=max(1, line // 2))
    if angle:
        layer = layer.rotate(angle, resample=Image.BICUBIC, center=(c, c))
    canvas.paste(layer, (int(cx - c), int(cy - c)), layer)


def net_image(size, line=(235, 240, 250), base=(18, 52, 40), step: int = 14) -> Image.Image:
    """A goal net: a diamond mesh of thin white lines over dark green."""
    image = Image.new("RGB", size, base)
    pen = ImageDraw.Draw(image)
    w, h = size
    for k in range(-h, w + h, step):
        pen.line([(k, 0), (k + h, h)], fill=line, width=1)
        pen.line([(k, h), (k + h, 0)], fill=line, width=1)
    return image


def draw_champion(canvas, box, radius: int = 28):
    """Champion frame (finish 1st in a /season league): a gold ring wrapped in shiny gold laurel leaves that run evenly round all four sides."""
    x0, y0, x1, y1 = box
    gold = ImageOps.colorize(diagonal(canvas.size), black=(150, 100, 14), white=(255, 236, 150))
    pen = ImageDraw.Draw(canvas)
    points = _frame_edge_points(x0 - 20, y0 - 20, x1 + 20, y1 + 20, radius + 20, 15)
    for px, py, nx, ny in points:
        base = math.atan2(nx, -ny)  # the way round the frame (clockwise)
        for off, fill in ((0.62, (232, 176, 40)), (-0.62, (255, 226, 120))):
            ang = base + off
            side = 3 if off > 0 else -3
            cx, cy = px + math.cos(ang) * 8 + nx * side, py + math.sin(ang) * 8 + ny * side
            draw_leaf(pen, cx, cy, ang, 12, fill, (110, 72, 8))
            pen.line([cx - math.cos(ang) * 7, cy - math.sin(ang) * 7, cx + math.cos(ang) * 7, cy + math.sin(ang) * 7], fill=(255, 248, 200), width=1)
    frame_ring(canvas, box, 14, 6, (255, 205, 70), radius, blur=4)
    frame_ring(canvas, box, 14, 14, gold, radius)
    frame_ring(canvas, box, 11, 2, (255, 250, 215), radius)
    frame_ring(canvas, box, 6, 2, (120, 80, 10), radius)
    frame_ring(canvas, box, 1, 2, (88, 58, 6), radius)
    frame_ring(canvas, box, 14, 2, (88, 58, 6), radius)


def draw_special_frame(canvas, box, style: str, radius: int = 28):
    """The unlockable frames: Quest Master, Hot streak, Pitch, Midnight, Rose gold, Hat-trick, Puzzle master, Stained glass, Golden gloves and Collector."""
    x0, y0, x1, y1 = box
    if style == "questmaster":
        gold = ImageOps.colorize(diagonal(canvas.size), black=(150, 100, 14), white=(255, 232, 140))
        frame_ring(canvas, box, 22, 28, (255, 200, 60), radius, blur=14)
        frame_ring(canvas, box, 22, 22, gold, radius)
        frame_ring(canvas, box, 4, 5, (20, 110, 70), radius)
        frame_ring(canvas, box, 1, 2, (96, 66, 8), radius)
        pen = ImageDraw.Draw(canvas)
        leaves = 9
        for index in range(leaves):
            y = y0 + (y1 - y0) * (index + 0.8) / (leaves + 0.6)
            draw_leaf(pen, x0 - 12, y, math.radians(-60 if index % 2 else -120), 22, (46, 160, 96), (16, 80, 48))
            draw_leaf(pen, x1 + 12, y, math.radians(-120 if index % 2 else -60), 22, (46, 160, 96), (16, 80, 48))
        for cx, cy in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
            draw_star(pen, cx, cy, 30, (96, 66, 8))
            draw_star(pen, cx, cy, 23, (255, 215, 80))
    elif style == "hotstreak":
        flames = ImageOps.colorize(diagonal(canvas.size), black=(190, 16, 8), white=(255, 225, 70))
        frame_ring(canvas, box, 20, 34, (255, 110, 20), radius, blur=16)
        # One continuous, gently licking flame all round the frame (lower at the bottom so it never touches the name).
        big = (canvas.size[0] * 2, canvas.size[1] * 2)  # drawn twice as large then shrunk, so the edges are smooth
        for amp, color in ((28, (255, 96, 18)), (19, (255, 170, 40)), (10, (255, 232, 110))):
            outline = flame_outline(box, radius, base=16, amp=amp, seed=0.0)
            mask = Image.new("L", big, 0)
            pen = ImageDraw.Draw(mask)
            pen.polygon([(px * 2, py * 2) for px, py in outline], fill=255)
            pen.rounded_rectangle([x0 * 2, y0 * 2, x1 * 2, y1 * 2], radius=radius * 2, fill=0)
            mask = mask.resize(canvas.size, Image.LANCZOS)
            canvas.paste(Image.new("RGB", canvas.size, color), (0, 0), mask)
        frame_ring(canvas, box, 20, 20, flames, radius)
        frame_ring(canvas, box, 1, 3, (110, 10, 0), radius)
    elif style == "pitch":
        grass = stripe_image(canvas.size, (28, 128, 48), (46, 164, 70))
        frame_ring(canvas, box, 24, 24, grass, radius)
        frame_ring(canvas, box, 21, 5, (248, 252, 248), radius)
        frame_ring(canvas, box, 3, 4, (248, 252, 248), radius)
        frame_ring(canvas, box, 1, 2, (10, 70, 25), radius)
        frame_ring(canvas, box, 24, 2, (10, 70, 25), radius)
        pen = ImageDraw.Draw(canvas)
        for cx, cy in ((x0 - 2, y0 - 2), (x1 + 2, y0 - 2), (x0 - 2, y1 + 2), (x1 + 2, y1 + 2)):
            pen.ellipse([cx - 11, cy - 11, cx + 11, cy + 11], fill=(248, 252, 248), outline=(10, 70, 25), width=2)
            pen.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], fill=(30, 30, 30))
    elif style == "midnight":
        night = ImageOps.colorize(diagonal(canvas.size), black=(8, 10, 40), white=(70, 40, 130))
        frame_ring(canvas, box, 20, 30, (90, 110, 255), radius, blur=14)
        frame_ring(canvas, box, 20, 20, night, radius)
        frame_ring(canvas, box, 4, 3, (150, 165, 255), radius)
        frame_ring(canvas, box, 1, 2, (215, 222, 255), radius)
        pen = ImageDraw.Draw(canvas)
        rng = random.Random(4)
        for _ in range(44):
            side = rng.choice("tblr")
            if side == "t":
                x, y = rng.uniform(x0 - 10, x1 + 10), y0 - rng.uniform(2, 36)
            elif side == "b":
                x, y = rng.uniform(x0 - 10, x1 + 10), y1 + rng.uniform(2, 36)
            elif side == "l":
                x, y = x0 - rng.uniform(2, 36), rng.uniform(y0, y1)
            else:
                x, y = x1 + rng.uniform(2, 36), rng.uniform(y0, y1)
            draw_star(pen, x, y, rng.choice((6, 8, 10, 13)), rng.choice(((255, 255, 255), (255, 240, 170), (190, 205, 255))))
    elif style == "rosegold":
        rose = ImageOps.colorize(diagonal(canvas.size), black=(170, 88, 92), white=(255, 222, 208))
        frame_ring(canvas, box, 20, 28, (255, 170, 170), radius, blur=12)
        frame_ring(canvas, box, 20, 20, rose, radius)
        frame_ring(canvas, box, 13, 4, (255, 245, 238), radius)
        frame_ring(canvas, box, 1, 3, (120, 56, 60), radius)
        pen = ImageDraw.Draw(canvas)
        for cx, cy in ((x0, y0), (x1, y0), (x0, y1), (x1, y1), ((x0 + x1) / 2, y0 - 10), ((x0 + x1) / 2, y1 + 10)):
            draw_gem(pen, cx, cy, 20, (255, 190, 200), (120, 56, 60))
    elif style == "hattrick":
        frame_ring(canvas, box, 21, 21, (20, 20, 24), radius)
        frame_ring(canvas, box, 21, 6, (250, 250, 250), radius)
        frame_ring(canvas, box, 8, 3, (255, 205, 60), radius)
        frame_ring(canvas, box, 1, 2, (10, 10, 12), radius)
        pen = ImageDraw.Draw(canvas)
        for index in range(3):
            cx = (x0 + x1) / 2 + (index - 1) * 56
            cy = y0 - 12 - (6 if index == 1 else 0)
            draw_star(pen, cx, cy, 30 if index == 1 else 25, (20, 20, 24))
            draw_star(pen, cx, cy, 24 if index == 1 else 19, (255, 215, 80))
        for cx, cy in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
            draw_star(pen, cx, cy, 14, (255, 215, 80))
    elif style == "stainedglass":
        scale, reach = 2, 70
        rx0, ry0 = max(0, int(x0 - reach)), max(0, int(y0 - reach))
        rx1, ry1 = min(canvas.size[0], int(x1 + reach)), min(canvas.size[1], int(y1 + reach))
        layer = Image.new("RGBA", ((rx1 - rx0) * scale, (ry1 - ry0) * scale), (0, 0, 0, 0))
        pen = ImageDraw.Draw(layer)
        rng = random.Random(11)
        count = max(18, int(2 * ((x1 - x0) + (y1 - y0)) / 52))
        outer, middle, inner = glass_points(
            [glass_path(box, 30, radius), glass_path(box, 16, radius), glass_path(box, 2, radius)], count, rng, 0.3, 0.25
        )
        palette = ((60, 130, 240), (40, 190, 175), (150, 100, 240), (240, 110, 170), (250, 190, 70))
        for k in range(count):
            n = (k + 1) % count
            for quad in ((outer[k], outer[n], middle[n], middle[k]), (middle[k], middle[n], inner[n], inner[k])):
                colour = rng.choice(palette)
                pts = [((px - rx0) * scale, (py - ry0) * scale) for px, py in quad]
                pen.polygon(pts, fill=colour + (225,))
                pen.polygon([pts[0], pts[1], ((pts[0][0] + pts[2][0]) / 2, (pts[0][1] + pts[2][1]) / 2)], fill=(255, 255, 255, 70))
                pen.line(pts + [pts[0]], fill=(18, 22, 44, 255), width=3 * scale)
        glow = layer.filter(ImageFilter.GaussianBlur(10))
        glow.putalpha(glow.getchannel("A").point(lambda v: int(v * 0.6)))
        for source in (glow, layer):
            shrunk = source.resize((rx1 - rx0, ry1 - ry0), Image.LANCZOS)
            canvas.paste(shrunk, (rx0, ry0), shrunk)
    elif style == "puzzlemaster":
        piece = 44
        palette = ((70, 130, 240), (60, 190, 170), (250, 190, 60), (240, 100, 120))
        board = Image.new("RGB", canvas.size)
        pen = ImageDraw.Draw(board)
        for i in range(canvas.size[0] // piece + 2):
            for j in range(canvas.size[1] // piece + 2):
                pen.rectangle([i * piece, j * piece, i * piece + piece, j * piece + piece], fill=palette[(i + 2 * j) % 4])
        frame_ring(canvas, box, 24, 24, (20, 24, 50), radius, blur=2)
        frame_ring(canvas, box, 22, 20, board, radius)
        frame_ring(canvas, box, 3, 3, (255, 255, 255), radius)
        frame_ring(canvas, box, 1, 2, (20, 24, 50), radius)
        pen = ImageDraw.Draw(canvas)
        # jigsaw knobs sticking out of the frame and sockets cut into it, alternating along every side
        span = 88
        for index in range(max(2, int((x1 - x0) / span))):
            cx = x0 + (index + 0.5) * (x1 - x0) / max(2, int((x1 - x0) / span))
            for cy, sign in ((y0 - 22, -1), (y1 + 22, 1)):
                colour = palette[(index + (0 if sign < 0 else 2)) % 4]
                if index % 2 == 0:
                    pen.ellipse([cx - 10, cy + sign * 6 - 10, cx + 10, cy + sign * 6 + 10], fill=colour, outline=(20, 24, 50), width=2)
                else:
                    pen.ellipse([cx - 8, cy + sign * 14 - 8, cx + 8, cy + sign * 14 + 8], fill=(20, 24, 50))
        for index in range(max(2, int((y1 - y0) / span))):
            cy = y0 + (index + 0.5) * (y1 - y0) / max(2, int((y1 - y0) / span))
            for cx, sign in ((x0 - 22, -1), (x1 + 22, 1)):
                colour = palette[(index + (1 if sign < 0 else 3)) % 4]
                if index % 2 == 1:
                    pen.ellipse([cx + sign * 6 - 10, cy - 10, cx + sign * 6 + 10, cy + 10], fill=colour, outline=(20, 24, 50), width=2)
                else:
                    pen.ellipse([cx + sign * 14 - 8, cy - 8, cx + sign * 14 + 8, cy + 8], fill=(20, 24, 50))
    elif style == "cloud":
        grad = Image.linear_gradient("L").resize(canvas.size, Image.Resampling.BILINEAR)
        sky = ImageOps.colorize(grad, black=(112, 184, 248), white=(214, 237, 255))
        frame_ring(canvas, box, 22, 24, (170, 215, 255), radius, blur=12)
        frame_ring(canvas, box, 24, 24, sky, radius)
        frame_ring(canvas, box, 24, 2, (96, 150, 214), radius)
        frame_ring(canvas, box, 2, 2, (255, 255, 255), radius)
        frame_ring(canvas, box, 1, 2, (96, 150, 214), radius)
        scale, reach = 2, 56
        rx0, ry0 = max(0, int(x0 - reach)), max(0, int(y0 - reach))
        rx1, ry1 = min(canvas.size[0], int(x1 + reach)), min(canvas.size[1], int(y1 + reach))
        layer = Image.new("RGBA", ((rx1 - rx0) * scale, (ry1 - ry0) * scale), (0, 0, 0, 0))
        shade = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        pen, shadow = ImageDraw.Draw(layer), ImageDraw.Draw(shade)

        def puff(cx, cy, width):
            cx, cy, width = (cx - rx0) * scale, (cy - ry0) * scale, width * scale
            for target, colour, drop in ((shadow, (70, 110, 170, 110), 4 * scale), (pen, (255, 255, 255, 255), 0)):
                for dx, dy, r in ((-0.30, 0.05, 0.19), (0.0, -0.10, 0.27), (0.30, 0.04, 0.2), (0.12, 0.06, 0.2), (-0.12, 0.08, 0.2)):
                    target.ellipse([cx + dx * width - r * width, cy + dy * width - r * width + drop, cx + dx * width + r * width, cy + dy * width + r * width + drop], fill=colour)
                target.rounded_rectangle([cx - 0.46 * width, cy + 0.02 * width + drop, cx + 0.46 * width, cy + 0.26 * width + drop], radius=int(0.12 * width), fill=colour)

        wide, tall = x1 - x0, y1 - y0
        across = max(2, int(wide / 78))
        for index in range(across):
            cx = x0 + wide * (index + 0.5) / across
            size = 58 if index % 2 == 0 else 44
            puff(cx, y0 - 8 + (0 if index % 2 == 0 else 3), size)
            puff(cx + 22, y1 + 8 - (0 if index % 2 == 0 else 3), 44 if index % 2 == 0 else 58)
        down = max(2, int(tall / 90))
        for index in range(down):
            cy = y0 + tall * (index + 0.5) / down
            puff(x0 - 8, cy, 46 if index % 2 == 0 else 38)
            puff(x1 + 8, cy + 10, 38 if index % 2 == 0 else 46)
        shade = shade.filter(ImageFilter.GaussianBlur(3 * scale))
        layer = Image.alpha_composite(shade, layer)
        shrunk = layer.resize((rx1 - rx0, ry1 - ry0), Image.LANCZOS)
        canvas.paste(shrunk, (rx0, ry0), shrunk)
        pen = ImageDraw.Draw(canvas)
        for cx, cy in ((x0 - 4, y0 - 4), (x1 + 4, y0 - 4), (x0 - 4, y1 + 4), (x1 + 4, y1 + 4)):
            draw_star(pen, cx, cy, 13, (255, 214, 90))
            draw_star(pen, cx, cy, 6, (255, 244, 190))
        for cx, cy in ((x0 + wide * 0.18, y0 - 26), (x1 - wide * 0.2, y1 + 26), (x0 - 26, y1 - tall * 0.22), (x1 + 26, y0 + tall * 0.2)):
            draw_star(pen, cx, cy, 6, (255, 226, 120))
    elif style == "tidebound":
        draw_tidebound(canvas, box, radius)
    elif style == "champion":
        draw_champion(canvas, box, radius)
    elif style == "goldengloves":
        gold = ImageOps.colorize(diagonal(canvas.size), black=(150, 100, 14), white=(255, 232, 140))
        frame_ring(canvas, box, 24, 30, (255, 200, 60), radius, blur=14)
        frame_ring(canvas, box, 24, 24, gold, radius)
        frame_ring(canvas, box, 19, 13, net_image(canvas.size), radius)
        frame_ring(canvas, box, 24, 2, (96, 66, 8), radius)
        frame_ring(canvas, box, 6, 2, (255, 244, 190), radius)
        frame_ring(canvas, box, 1, 2, (96, 66, 8), radius)
        pen = ImageDraw.Draw(canvas)
        for cx, cy, angle in ((x0 - 2, y0 - 2, 40), (x1 + 2, y0 - 2, -40), (x0 - 2, y1 + 2, 140), (x1 + 2, y1 + 2, -140)):
            draw_glove(canvas, cx, cy, 54, (255, 214, 80), (96, 66, 8), (200, 140, 30), angle)
        for cx in ((x0 + x1) / 2 - 44, (x0 + x1) / 2, (x0 + x1) / 2 + 44):
            draw_star(pen, cx, y0 - 14, 12 if cx == (x0 + x1) / 2 else 9, (255, 226, 110))
    elif style in PASS_FRAMES:
        draw_pass_frame(canvas, box, style, radius)
    elif style in ("collector_silver", "collector_gold"):
        if style == "collector_gold":
            metal = ImageOps.colorize(diagonal(canvas.size), black=(160, 108, 16), white=(255, 240, 160))
            glow, light, dark, gem = (255, 205, 70), (255, 248, 200), (110, 76, 8), (255, 235, 130)
        else:
            metal = ImageOps.colorize(diagonal(canvas.size), black=(110, 118, 136), white=(246, 250, 255))
            glow, light, dark, gem = (190, 215, 255), (255, 255, 255), (70, 76, 92), (225, 238, 255)
        frame_ring(canvas, box, 20, 28, glow, radius, blur=12)
        frame_ring(canvas, box, 20, 20, metal, radius)
        frame_ring(canvas, box, 12, 3, light, radius)
        frame_ring(canvas, box, 1, 3, dark, radius)
        pen = ImageDraw.Draw(canvas)
        studs = max(8, int((x1 - x0) / 34))
        for index in range(studs):
            cx = x0 + (x1 - x0) * (index + 0.5) / studs
            for cy in (y0 - 10, y1 + 10):
                pen.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=light, outline=dark, width=2)
        for cx, cy in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
            draw_gem(pen, cx, cy, 20, gem, dark)


async def frame_lock_reason(player: Player, key: str) -> str | None:
    """None if the player may use this frame, otherwise what they still have to do (a phrase like 'own a ...')."""
    extra = player.extra_data or {}
    raw = extra.get(QSTATS_KEY)
    stats = raw if isinstance(raw, dict) else {}
    granted = stats.get("pass_frames")
    if isinstance(granted, list) and key in granted:
        return None
    kept = stats.get("kept_frames")  # frames earned by owning clubs stay unlocked, even after the club is sold
    if isinstance(kept, list) and key in kept:
        return None
    if key in PASS_FRAMES:
        return f"reach the club pass tier that rewards it (/{CLUB_GROUP} pass)"
    field = FRAME_UNLOCKS.get(key)
    if field is not None:
        if field == "legacy":
            unlocked = await ClubOwnership.objects.filter(player=player, club__is_legacy=True).aexists()
            need = f"own a legacy {LEGACY_MARK} club"
        else:
            unlocked = await ClubOwnership.objects.filter(player=player, **{f"{field}__gt": 0}).aexists()
            tier = field.removesuffix("_count")
            need = f"own {'an' if tier == 'eclipse' else 'a'} {TIER_NAME[tier]} {TIER_EMOJI[tier]} club"
        return None if unlocked else need
    if key == "questmaster":
        return None if stats.get("quest_master") else f"finish all of a week's quests in /{QUESTS_GROUP} weekly"
    if key == "hotstreak":
        best = extra.get(ENDLESS_BEST_KEY, 0)
        if isinstance(best, int) and best >= FRAME_HOT_STREAK:
            return None
        return f"score {FRAME_HOT_STREAK} in a row in /penalty endless"
    if key == "pitch":
        if int(stats.get("bot_wins", 0) or 0) >= FRAME_PITCH_WINS:
            return None
        return f"win {FRAME_PITCH_WINS} games of /penalty bot"
    if key == "midnight":
        current = extra.get(STREAK_KEY, 0)
        best = max(int(stats.get("best_streak", 0) or 0), current if isinstance(current, int) else 0)
        if best >= FRAME_MIDNIGHT_STREAK:
            return None
        return f"reach a {FRAME_MIDNIGHT_STREAK}-day streak with /earncoins daily"
    if key == "hattrick":
        return None if stats.get("hattrick") else "catch all 3 clubs in a triple round"
    if key == "stainedglass":
        done = stats.get("logos_complete")
        if isinstance(done, list) and len(done) >= FRAME_GLASS_LOGOS:
            return None
        return f"complete {FRAME_GLASS_LOGOS} league logos (collect all {FRAGMENT_COUNT} fragments of each)"
    if key == "cloud":
        done = int(stats.get("scouts_done", 0) or 0)
        if done >= FRAME_SCOUTS:
            return None
        return f"finish {FRAME_SCOUTS} scouting missions with /{CLUB_GROUP} scout ({min(done, FRAME_SCOUTS)}/{FRAME_SCOUTS})"
    if key == "goldengloves":
        saves = int(stats.get("keeper_saves", 0) or 0)
        if saves >= FRAME_GLOVES_SAVES:
            return None
        return f"make {FRAME_GLOVES_SAVES} saves in /penalty goalkeeper ({min(saves, FRAME_GLOVES_SAVES)}/{FRAME_GLOVES_SAVES})"
    if key == "tidebound":
        if int(stats.get("odyssey_flawless", 0) or 0) >= 1:
            return None
        if int(stats.get("odysseys", 0) or 0) >= FRAME_ODYSSEYS:  # earned with the old rule (finish 5 Odysseys)
            return None
        return "win a Derby Clash Odyssey with /derbyclash odyssey and keep all 3 of your clubs alive until the end"
    if key == "champion":
        season = extra.get("catchcoins_season")
        season_stats = season.get("stats") if isinstance(season, dict) else None
        titles = season_stats.get("titles") if isinstance(season_stats, dict) else 0
        if isinstance(titles, int) and titles >= 1:
            return None
        return "finish 1st in a /season league"
    if key == "puzzlemaster":
        if puzzle_frame_earned(stats):
            return None
        return f"win {FRAME_PUZZLE_WINS} puzzles with /{CLUB_GROUP} puzzle or /{CLUB_GROUP} puzzle-hard ({min(int(stats.get('puzzle_wins', 0) or 0), FRAME_PUZZLE_WINS)}/{FRAME_PUZZLE_WINS})"
    if key in OWNERSHIP_FRAMES:
        rows = [(row[0], row[1]) async for row in Club.objects.filter(enabled=True, is_secret=False).values_list("id", "family_id")]
        owned = {
            club_id
            async for club_id in ClubOwnership.objects.filter(player=player, club__enabled=True).values_list(
                "club_id", flat=True
            )
        }
        ids = {row[0] for row in rows}
        have = len(ids & owned)
        if key == "rosegold":
            families: dict[int, set[int]] = {}
            for club_id, family_id in rows:
                if family_id is not None:
                    families.setdefault(family_id, set()).add(club_id)
            if any(members <= owned for members in families.values()):
                return None
            return "own every club in one family"
        if key == "collector_silver":
            return None if ids and have * 2 >= len(ids) else "own half of all clubs"
        return None if ids and have == len(ids) else "own every club"
    return None


async def frame_lock_map(player: Player, keys=None) -> dict[str, str | None]:
    """{frame: None if the player has it, otherwise what they still have to do} for these frames (all frames by default)."""
    keys = list(FRAMES if keys is None else keys)
    reasons = await asyncio.gather(*(frame_lock_reason(player, key) for key in keys))
    return dict(zip(keys, reasons))


def build_showcase(slots, theme, frame: str = "none") -> bytes:
    """Your favourite clubs on a podium: 2nd on the left, a bigger 1st in the middle and 3rd on the right."""
    width = 2 * SHOWCASE_MARGIN + sum(entry[1] for entry in SHOWCASE_PODIUM) + (len(SHOWCASE_PODIUM) - 1) * SHOWCASE_GAP
    tallest = max(size + SHOWCASE_BELOW + block for _slot, size, block, _c, _e in SHOWCASE_PODIUM)
    height = SHOWCASE_TOP + tallest + SHOWCASE_BOTTOM
    base = height - SHOWCASE_BOTTOM
    canvas = Image.new("RGB", (width, height), theme["bg"])
    draw = ImageDraw.Draw(canvas, "RGBA")
    big_font = get_font(34)
    small_font = get_font(30)
    number_font = get_font(44)

    draw.line([(SHOWCASE_PAD, base), (width - SHOWCASE_PAD, base)], fill=theme["line"], width=4)

    x = SHOWCASE_MARGIN
    for position, (index, tile, block, block_color, block_edge) in enumerate(SHOWCASE_PODIUM):
        y = base - block - SHOWCASE_BELOW - tile
        first = index == 0

        slot = slots[index] if index < len(slots) else None
        if slot is None:
            label, data, tier = "Empty slot", None, "normal"
        else:
            label, data, tier = slot

        # The podium block carries the place number and the club's name, so there's no separate caption.
        block_width = tile + 40
        draw.rounded_rectangle([x - 20, base - block, x + tile + 20, base], radius=12, fill=block_color, outline=block_edge, width=4)
        number = str(index + 1)
        number_width = draw.textlength(number, font=number_font)
        name_font = big_font if first else small_font
        name = fit_text(draw, label, name_font, block_width - 48 - number_width - 20)
        name_width = draw.textlength(name, font=name_font)
        start = x - 20 + (block_width - (number_width + 20 + name_width)) / 2
        middle = base - block / 2
        draw.text((start, middle - 26), number, font=number_font, fill=(40, 30, 10))
        draw.text((start + number_width + 20, middle - 17), name, font=name_font, fill=(40, 30, 10))

        draw.rounded_rectangle([x, y, x + tile, y + tile], radius=28, fill=theme["slot"])

        if tier in ART_TIERS:
            art = slot_art(tier, tile + 1, tile + 1, 28, (tile - 40, tile - 40))
            canvas.paste(art, (x, y), art)

        if data:
            try:
                with Image.open(io.BytesIO(data)) as source:
                    logo = ImageOps.contain(source.convert("RGBA"), (tile - 40, tile - 40))
                logo = apply_tier(logo, tier)
                canvas.paste(logo, (x + (tile - logo.width) // 2, y + (tile - logo.height) // 2), logo)
                if tier != "normal":
                    add_sparkles(draw, (x + 20, y + 20, x + tile - 20, y + tile - 20), 6, 7, 16, TIER_SPARKS[tier])
            except Exception:
                log.exception("Could not draw a showcase image")

        if frame != "none":
            draw_frame(canvas, (x, y, x + tile, y + tile), frame, 28)
        if first:
            draw_star(draw, x + tile // 2, y - 78, 24, (255, 215, 80))

        x += tile + SHOWCASE_GAP

    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


_tier_icon_cache: dict = {}


def tier_icon(tier: str, size: int = 22) -> Image.Image:
    """The tier's emoji as a small RGBA picture (cached)."""
    key = (tier, size)
    if key not in _tier_icon_cache:
        if tier == "darkvoid":
            _tier_icon_cache[key] = darkvoid_icon(size)
        else:
            with Image.open(io.BytesIO(base64.b64decode(TIER_ICON_DATA[tier]))) as source:
                _tier_icon_cache[key] = source.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    return _tier_icon_cache[key]


def darkvoid_icon(size: int = 22) -> Image.Image:
    """The Dark Void symbol (⛓️): two linked chain rings on a dark red disc, drawn here because the picture drawer has no emoji font."""
    k = 8
    big = Image.new("RGBA", (size * k, size * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    s = size * k
    d.ellipse([0, 0, s - 1, s - 1], fill=(40, 6, 12, 255), outline=(190, 40, 52, 255), width=max(1, s // 14))
    w = max(2, s // 11)
    d.rounded_rectangle([s * .15, s * .30, s * .56, s * .70], radius=s * .17, outline=(235, 120, 120, 255), width=w)
    d.rounded_rectangle([s * .44, s * .30, s * .85, s * .70], radius=s * .17, outline=(255, 190, 185, 255), width=w)
    return big.resize((size, size), Image.Resampling.LANCZOS)


def owned_tiers(shiny: int, prismatic: int, cosmic: int, eclipse: int = 0, supernova: int = 0, darkvoid: int = 0) -> tuple[str, ...]:
    """Every special tier a player owns of a club, rarest first (the symbols drawn on a gallery slot)."""
    return tuple(
        tier
        for tier, amount in (("supernova", supernova), ("eclipse", eclipse), ("darkvoid", darkvoid), ("cosmic", cosmic), ("prismatic", prismatic), ("shiny", shiny))
        if amount
    )


def draw_tier_symbols(canvas, draw, right: int, top: int, tiers) -> int:
    """A small pill of tier symbols in the top right corner of a gallery slot: one for every special tier owned.
    Returns how much room it took (0 when there is nothing to draw)."""
    if not tiers:
        return 0
    icon = 22
    gap = 4
    width = len(tiers) * icon + (len(tiers) - 1) * gap + 12
    left = right - width
    draw.rounded_rectangle([left, top, right, top + icon + 8], radius=12, fill=(70, 72, 92, 215))
    x = left + 6
    for tier in tiers:
        picture = tier_icon(tier, icon)
        canvas.paste(picture, (x, top + 4), picture)
        x += icon + gap
    return width


@functools.lru_cache(maxsize=256)
def frame_badge_picture(key: str, bg: tuple, slot: tuple, size: int, locked: bool = False) -> Image.Image:
    """The very same picture as the "frame unlocked" message (an empty slot wearing the frame), made smaller.

    A frame the player hasn't unlocked is drawn in grey and slightly dimmed, so its colours don't spoil the design.
    """
    png = build_frame_preview(None, key, {"bg": slot, "slot": bg})  # swapped so the picture blends into the badge
    with Image.open(io.BytesIO(png)) as source:
        picture = source.convert("RGB").resize((size, size), Image.Resampling.LANCZOS)
    if locked:
        grey = ImageOps.grayscale(picture).convert("RGB")
        picture = Image.blend(grey, Image.new("RGB", grey.size, slot), 0.35)
    return picture


def draw_frame_badges(canvas, draw, entries, theme):
    """The frame pages of the gallery: one badge per frame, using the same picture as the "frame unlocked" message. Locked frames show a ? instead of their name."""
    sw, sh, pad, header = GALLERY_SLOT_W, GALLERY_SLOT_H, GALLERY_PAD, GALLERY_HEADER
    name_font = get_font(25)
    picture_size = 196
    for position, (key, unlocked) in enumerate(entries):
        x = pad + (position % GALLERY_COLS) * (sw + pad)
        y = header + pad + (position // GALLERY_COLS) * (sh + pad)
        draw.rounded_rectangle([x, y, x + sw, y + sh], radius=22, fill=theme["slot"], outline=theme["accent"] if unlocked else theme["line"], width=4 if unlocked else 2)
        try:
            picture = frame_badge_picture(key, tuple(theme["bg"]), tuple(theme["slot"]), picture_size, not unlocked)
            canvas.paste(picture, (x + (sw - picture_size) // 2, y + 8))
        except Exception:
            log.exception("Could not draw a frame badge")
        label = FRAMES[key].split(" (")[0] if unlocked else "?"
        label = fit_text(draw, label, name_font, sw - 24)
        draw.text((x + (sw - draw.textlength(label, font=name_font)) / 2, y + sh - 42), label, font=name_font, fill=theme["text"] if unlocked else theme["line"])


def draw_ticked(canvas, x: int, y: int, sw: int, sh: int):
    """/bingo card: a ticked square gets a green tint, a green border and a tick in the top left corner."""
    over = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    ImageDraw.Draw(over).rounded_rectangle([0, 0, sw - 1, sh - 1], radius=22, fill=(20, 90, 45, 120))
    canvas.paste(over, (x, y), over)
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([x, y, x + sw - 1, y + sh - 1], radius=22, outline=(80, 200, 120), width=6)
    d.ellipse([x + 10, y + 10, x + 54, y + 54], fill=(70, 190, 110), outline=(255, 255, 255), width=2)
    d.line([(x + 21, y + 33), (x + 29, y + 42), (x + 44, y + 22)], fill=(255, 255, 255), width=6)


def build_gallery_page(page, images, theme, album_title: str) -> bytes:
    cols, rows = page.get("cols", GALLERY_COLS), page.get("rows", GALLERY_ROWS)
    noted = bool(page.get("notes"))  # /picks: a small line under every name ("(New)"), so the slot is a bit taller
    extra = 22 if noted else 0
    sw, sh, pad, header = GALLERY_SLOT_W, GALLERY_SLOT_H + extra, GALLERY_PAD, GALLERY_HEADER
    lh = sh - extra  # the height the logo and the name are laid out in
    names = not page.get("no_names")  # /bingo card: no name under the logo, so the logo gets the room
    name_room = 100 if names else 62
    ticked = page.get("ticked") or ()  # /bingo card: positions that are ticked (green tint, tick, green border)
    width = cols * sw + (cols + 1) * pad
    height = header + rows * sh + (rows + 1) * pad
    canvas = Image.new("RGB", (width, height), theme["bg"])
    draw = ImageDraw.Draw(canvas, "RGBA")
    album_font = get_font(30)
    title_font = get_font(58)
    count_font = get_font(44)
    name_font = get_font(25)
    number_font = get_font(26)
    badge_font = get_font(20)
    mark_font = get_font(84)

    count_text = page.get("count_text") or f"{page['owned']}/{page['total']}"
    count_width = draw.textlength(count_text, font=count_font)
    draw.text((pad, 14), fit_text(draw, album_title, album_font, width - 2 * pad), font=album_font, fill=theme["accent"])
    title = fit_text(draw, page["title"].upper(), title_font, int(width - count_width - 3 * pad))
    draw.text((pad, 52), title, font=title_font, fill=theme["text"])
    draw.text((width - pad - count_width, 62), count_text, font=count_font, fill=theme["accent"])
    draw.line([(pad, header - 8), (width - pad, header - 8)], fill=theme["line"], width=4)

    if page.get("logo") is not None:  # a league logo page: only the fragments you own, side by side
        area_w, area_h = width - 2 * pad, height - header - 2 * pad
        picture = fragment_canvas(images.get("logo"), page["have"], area_w, area_h, 50, page.get("finished_tier"))
        mask = Image.new("L", picture.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, area_w - 1, area_h - 1], radius=22, fill=255)
        canvas.paste(picture, (pad, header + pad), mask)
        out = io.BytesIO()
        canvas.save(out, format="PNG")
        return out.getvalue()

    if page.get("frames") is not None:  # a page of frame badges
        draw_frame_badges(canvas, draw, page["frames"], theme)
        out = io.BytesIO()
        canvas.save(out, format="PNG")
        return out.getvalue()

    for position, (club, owned, tier, number, count, *rest) in enumerate(page["entries"]):
        marks = rest[0] if rest else ()
        note = rest[1] if len(rest) > 1 else ""
        col = position % cols
        row = position // cols
        x = pad + col * (sw + pad)
        y = header + pad + row * (sh + pad)

        if club is None:  # /bingo card: the wildcard square in the middle (any prismatic or cosmic club)
            draw.rounded_rectangle([x, y, x + sw, y + sh], radius=22, fill=theme["slot"], outline=(255, 255, 255, 255), width=6)
            art = slot_art("prismatic", sw + 1, sh + 1, 22, (sw - 40, lh - name_room), 36 + (lh - name_room) // 2, True)
            canvas.paste(art, (x, y), art)
            draw.rounded_rectangle([x, y, x + sw, y + sh], radius=22, outline=(255, 255, 255, 255), width=6)
            cx, cy = x + sw // 2, y + sh // 2 - 14
            draw.ellipse([cx - 62, cy - 62, cx + 62, cy + 62], fill=(20, 20, 34, 255), outline=(255, 255, 255, 255), width=4)
            draw.text((cx, cy), "?", font=get_font(84), fill=(255, 255, 255, 255), anchor="mm")
            draw.text((x + sw // 2, y + sh - 34), "Wildcard", font=get_font(30), fill=(255, 255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(20, 20, 34, 255))
            if position in ticked:
                draw_ticked(canvas, x, y, sw, sh)
            continue

        special = owned and tier != "normal"
        secret = club.is_secret  # the purple border shows before you catch it, like the legacy and featured ones
        outline, line_width = theme["line"], 2
        if special:
            outline, line_width = TIER_OUTLINE[tier], 6
        elif secret:
            outline, line_width = SECRET_OUTLINE, 6
        elif club.featured:
            outline, line_width = (255, 120, 40), 6
        elif club.is_legacy:
            outline, line_width = (255, 200, 60), 6
        box = [x, y, x + sw, y + sh]
        draw.rounded_rectangle(box, radius=22, fill=theme["slot"], outline=outline, width=line_width)
        if secret and not special:  # a thin black line just inside the purple border
            draw.rounded_rectangle([x + 6, y + 6, x + sw - 6, y + sh - 6], radius=17, outline=(0, 0, 0, 255), width=2)

        on_art = owned and tier in ART_TIERS
        if on_art:
            art = slot_art(tier, sw + 1, sh + 1, 22, (sw - 40, lh - name_room), 36 + (lh - name_room) // 2, True)
            canvas.paste(art, (x, y), art)
            draw.rounded_rectangle(box, radius=22, outline=outline, width=line_width)
            if tier in ("prismatic", "cosmic", "eclipse", "supernova", "darkvoid"):  # a shiny gradient border (rainbow / violet and cyan / amber and gold / violet, cyan and pink / blood red) instead of the flat outline
                try:
                    border, edge = load_sibling("shiny").ring(sw, sh, 22, 6, tier, (position * 0.13) % 1)
                    canvas.paste(border, (x - edge, y - edge), border)
                except Exception:
                    log.exception("Could not draw the shiny border")

        if owned:
            data = images.get(club.id)
            if data:
                try:
                    with Image.open(io.BytesIO(data)) as source:
                        logo = ImageOps.contain(source.convert("RGBA"), (sw - 40, lh - name_room))
                    logo = apply_tier(logo, tier)
                    canvas.paste(logo, (x + (sw - logo.width) // 2, y + 36 + (lh - name_room - logo.height) // 2), logo)
                except Exception:
                    log.exception("Could not draw a gallery image")
            name = fit_text(draw, club.name, name_font, sw - 24) if names else ""
            name_width = draw.textlength(name, font=name_font)
            if not names:
                pass
            elif on_art:
                draw.text(
                    (x + (sw - name_width) / 2, y + lh - 44),
                    name,
                    font=name_font,
                    fill=(250, 250, 255, 255),
                    stroke_width=2,
                    stroke_fill=(0, 0, 0, 210),
                )
            else:
                draw.text((x + (sw - name_width) / 2, y + lh - 44), name, font=name_font, fill=theme["text"])
            if note:
                note_width = draw.textlength(note, font=badge_font)
                draw.text((x + (sw - note_width) / 2, y + lh - 14), note, font=badge_font, fill=(110, 230, 140, 255), stroke_width=2, stroke_fill=(0, 0, 0, 200))
            if special:
                add_sparkles(draw, (x + 14, y + 40, x + sw - 14, y + sh - 60), 4, 6, 12, TIER_SPARKS[tier])
            if page.get("numbered"):  # /picks: the number of the button that picks this slot
                draw.ellipse([x + 10, y + 10, x + 46, y + 46], fill=(20, 22, 34, 235), outline=(255, 255, 255, 255), width=2)
                draw.text((x + 28, y + 28), str(number), font=get_font(26), fill=(255, 255, 255, 255), anchor="mm")
            elif count >= 2:
                badge = f"x{count}"
                badge_width = draw.textlength(badge, font=badge_font)
                draw.rounded_rectangle(
                    [x + 10, y + 10, x + 10 + badge_width + 16, y + 36], radius=10, fill=(0, 0, 0, 150)
                )
                draw.text((x + 18, y + 12), badge, font=badge_font, fill=(255, 255, 255, 255))
            symbols_width = draw_tier_symbols(canvas, draw, x + sw - 10, y + 8, marks)
            if position in ticked:
                draw_ticked(canvas, x, y, sw, sh)
        else:
            symbols_width = 0
            mark_width = draw.textlength("?", font=mark_font)
            draw.text((x + (sw - mark_width) / 2, y + 62), "?", font=mark_font, fill=theme["line"])
            label = f"No. {number}"
            label_width = draw.textlength(label, font=number_font)
            draw.text((x + (sw - label_width) / 2, y + sh - 44), label, font=number_font, fill=theme["line"])

        mark_x = x + sw - 26 - (symbols_width + 6 if symbols_width else 0)  # the legacy star and featured flame sit left of the tier symbols
        mark_y = y + 23
        if secret:
            draw_secret_mark(draw, mark_x, mark_y, 14, (160, 80, 235, 255))
            mark_x -= 32
        if club.is_legacy:
            draw_star(draw, mark_x, mark_y, 13, (255, 200, 60, 255))
            mark_x -= 32
        if club.featured:
            draw_flame(draw, mark_x, mark_y, 13, (255, 120, 40, 255))
            mark_x -= 32

    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


GRAVEYARD_KEY = "catchcoins_graveyard"  # extra_data: {club id: {tier: copies sacrificed}}
GRAVEYARD_THEME = {"bg": (22, 8, 12), "slot": (24, 12, 16), "text": (236, 214, 214), "accent": (230, 90, 100), "line": (120, 40, 50)}


def graveyard_of(extra_data) -> dict:
    """The sacrificed copies of a player: {club id: {tier: count}} (only whole positive numbers are kept)."""
    raw = (extra_data or {}).get(GRAVEYARD_KEY)
    out: dict = {}
    if not isinstance(raw, dict):
        return out
    for club_id, tiers in raw.items():
        try:
            cid = int(club_id)
        except (TypeError, ValueError):
            continue
        if not isinstance(tiers, dict):
            continue
        kept = {t: int(n) for t, n in tiers.items() if (t in TIER_NAME or t == "normal") and isinstance(n, int) and n > 0}
        if kept:
            out[cid] = kept
    return out


async def bury_copies(user_id: int, club_id: int, tier: str, qty: int) -> None:
    """Write sacrificed copies in the player's graveyard (/sacrifice graveyard)."""
    if qty <= 0:
        return
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        extra = dict(player.extra_data or {})
        grave = {str(k): dict(v) for k, v in graveyard_of(extra).items()}
        tiers = grave.setdefault(str(club_id), {})
        tiers[tier] = tiers.get(tier, 0) + int(qty)
        extra[GRAVEYARD_KEY] = grave
        player.extra_data = extra
        await player.asave(update_fields=["extra_data"])


def ghostly(logo: Image.Image) -> Image.Image:
    """A club logo as a faded, reddish ghost."""
    grey = ImageOps.grayscale(logo.convert("RGB"))
    tinted = ImageOps.colorize(grey, (30, 10, 14), (205, 160, 165)).convert("RGBA")
    alpha = logo.convert("RGBA").getchannel("A").point(lambda v: int(v * 0.62))
    tinted.putalpha(alpha)
    return tinted


def build_graveyard_page(page, images) -> bytes:
    """One page of /sacrifice graveyard: the gallery slots in a faded, ghost style on the Dark Void Market backdrop.
    page["entries"]: (club, True, tier, number, copies, tiers) like the gallery."""
    cols, rows = GALLERY_COLS, GALLERY_ROWS
    sw, sh, pad, header = GALLERY_SLOT_W, GALLERY_SLOT_H, GALLERY_PAD, GALLERY_HEADER
    theme = GRAVEYARD_THEME
    width = cols * sw + (cols + 1) * pad
    height = header + rows * sh + (rows + 1) * pad
    try:
        back = ImageOps.fit(load_sibling("market").backdrop().convert("RGB"), (width, height), method=Image.LANCZOS)
        canvas = Image.alpha_composite(back.convert("RGBA"), Image.new("RGBA", (width, height), (0, 0, 0, 110))).convert("RGB")
    except Exception:
        log.exception("Could not draw the graveyard backdrop")
        canvas = Image.new("RGB", (width, height), theme["bg"])
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.rectangle([0, 0, width, header - 8], fill=(10, 4, 6, 150))
    album_font, title_font, count_font = get_font(30), get_font(58), get_font(40)
    name_font, badge_font = get_font(25), get_font(22)
    count_text = page["count_text"]
    count_width = draw.textlength(count_text, font=count_font)
    draw.text((pad, 14), fit_text(draw, page["album"], album_font, width - 2 * pad), font=album_font, fill=theme["accent"])
    draw.text((pad, 52), "GRAVEYARD", font=title_font, fill=theme["text"], stroke_width=2, stroke_fill=(0, 0, 0, 220))
    draw.text((width - pad - count_width, 66), count_text, font=count_font, fill=theme["accent"], stroke_width=2, stroke_fill=(0, 0, 0, 220))
    draw.line([(pad, header - 8), (width - pad, header - 8)], fill=theme["line"], width=4)
    for position, (club, _owned, tier, _number, count, marks) in enumerate(page["entries"]):
        x = pad + (position % cols) * (sw + pad)
        y = header + pad + (position // cols) * (sh + pad)
        box = [x, y, x + sw, y + sh]
        outline = tuple(int(c * 0.55) for c in TIER_OUTLINE.get(tier, (150, 60, 70)))
        draw.rounded_rectangle(box, radius=22, fill=(14, 6, 9, 175), outline=outline + (255,), width=4)
        data = images.get(club.id)
        if data:
            try:
                with Image.open(io.BytesIO(data)) as source:
                    logo = ImageOps.contain(source.convert("RGBA"), (sw - 40, sh - 100))
                logo = ghostly(logo)
                canvas.paste(logo, (x + (sw - logo.width) // 2, y + 36 + (sh - 100 - logo.height) // 2), logo)
            except Exception:
                log.exception("Could not draw a graveyard image")
        name = fit_text(draw, club.name, name_font, sw - 24)
        name_width = draw.textlength(name, font=name_font)
        draw.text((x + (sw - name_width) / 2, y + sh - 44), name, font=name_font, fill=(214, 190, 192, 235), stroke_width=2, stroke_fill=(0, 0, 0, 210))
        badge = f"x{count}"
        badge_width = draw.textlength(badge, font=badge_font)
        draw.rounded_rectangle([x + 10, y + 10, x + 10 + badge_width + 16, y + 38], radius=10, fill=(0, 0, 0, 170))
        draw.text((x + 18, y + 12), badge, font=badge_font, fill=(235, 120, 126, 255))
        draw_tier_symbols(canvas, draw, x + sw - 10, y + 8, marks)
    for position in range(len(page["entries"]), cols * rows):  # an empty plot
        x = pad + (position % cols) * (sw + pad)
        y = header + pad + (position // cols) * (sh + pad)
        draw.rounded_rectangle([x, y, x + sw, y + sh], radius=22, fill=(8, 3, 5, 70), outline=(90, 34, 42, 120), width=2)
    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


def build_graveyard_pages(album, grave: dict, album_title: str):
    """(pages, family_pages, clubs, copies) of the graveyard: the sacrificed clubs in the order of the album, 15 to a page, with no gaps."""
    entries = []
    family_starts: list = []
    copies = 0
    for title, members, _owned, _total in album.groups:
        first = len(entries)
        for club in members:
            tiers = grave.get(club.id)
            if not tiers:
                continue
            total = sum(tiers.values())
            copies += total
            best = next((t for t in ("supernova", "eclipse", "darkvoid", "cosmic", "prismatic", "shiny", "normal") if tiers.get(t)), "normal")
            marks = owned_tiers(*(tiers.get(t, 0) for t in ("shiny", "prismatic", "cosmic", "eclipse", "supernova", "darkvoid")))
            entries.append((club, True, best, album.numbers.get(club.id, 0), total, marks))
        if title is not None and len(entries) > first:
            family_starts.append((title, first))
    pages = []
    for start in range(0, len(entries), GALLERY_PER_PAGE):
        pages.append(
            {
                "album": album_title,
                "count_text": f"{copies} laid to rest",
                "entries": entries[start : start + GALLERY_PER_PAGE],
            }
        )
    return pages, {title: first // GALLERY_PER_PAGE for title, first in family_starts}, len(entries), copies


def weighted_sample(items, weights, k):
    items = list(items)
    weights = list(weights)
    chosen = []
    for _ in range(min(k, len(items))):
        if sum(weights) <= 0:
            weights = [1.0] * len(items)
        index = random.choices(range(len(items)), weights=weights, k=1)[0]
        chosen.append(items.pop(index))
        weights.pop(index)
    return chosen


def legacy_sample(rows, k: int, legacy_chance: float, repeat: bool = False) -> list:
    """Pick k club ids from rows of (id, is_legacy, weight). Every pick is a legacy club with exactly `legacy_chance` (as long as both
    kinds are left), then the club inside that kind is chosen by its weight. `repeat`: the same club may come up more than once."""
    legacy = [(row[0], row[2]) for row in rows if row[1]]
    normal = [(row[0], row[2]) for row in rows if not row[1]]
    chosen = []
    for _ in range(k if repeat else min(k, len(legacy) + len(normal))):
        pool = legacy if legacy and (not normal or random.random() < legacy_chance) else normal
        if not pool:
            break
        index = random.choices(range(len(pool)), weights=[w for _, w in pool], k=1)[0]
        chosen.append(pool[index][0] if repeat else pool.pop(index)[0])
    return chosen


def pack_sample(rows, k: int, boost=()) -> list:
    """Pick k different club ids for a pack from rows of (id, is_legacy): the legacy chance is LEGACY_PACK_CHANCE (1 in 15).
    `boost`: club ids that have BLOOD_MOON_WEIGHT times the weight (the altar clubs during the Blood Moon)."""
    return legacy_sample([(row[0], row[1], float(BLOOD_MOON_WEIGHT) if row[0] in boost else 1.0) for row in rows], k, LEGACY_PACK_CHANCE)


async def altar_club_ids() -> set:
    """The ids of the clubs on the Sacrifice Altar right now (the running bounties, all three pages, legacy included)."""
    return {club_id async for club_id in Bounty.objects.filter(active=True).values_list("club_id", flat=True)}


MOON_IDS: frozenset = frozenset()  # the altar clubs while the Blood Moon is on (kept fresh by moon_ids(), used by moon_kind())


async def moon_ids() -> frozenset:
    """The ids of the clubs on the Sacrifice Altar while the Blood Moon is on, or an empty set while it is off (admin panel: Special events)."""
    global MOON_IDS
    try:
        flags = await load_events()
        MOON_IDS = frozenset(await altar_club_ids()) if flags["blood_moon"] else frozenset()
    except Exception:
        log.exception("Could not read the Blood Moon switch")
        MOON_IDS = frozenset()
    return MOON_IDS


def moon_kind(club: Club, tier: str) -> str:
    """club_kind(), except that the plain version of an altar club drawn during the Blood Moon gets the red background."""
    if tier == "normal" and club.id in MOON_IDS:
        return "bloodmoon"
    return club_kind(club, tier)


async def pick_clubs(count: int, secret: bool = False, blood_moon: bool | None = None):
    """Pick clubs like a spawn does. Secret clubs (only from natural spawns and the guess games) are included only when `secret` is on.
    The clubs on the Sacrifice Altar have BLOOD_MOON_WEIGHT times the weight while the Blood Moon is on (`blood_moon` None: read the switch, True/False: force it)."""
    await load_events()  # Blue Hour and Singularity Night change the odds of the versions rolled below
    if blood_moon is None:
        altar = set(await moon_ids())
    else:
        altar = await altar_club_ids() if blood_moon else set()
    boost = lambda club_id: BLOOD_MOON_WEIGHT if club_id in altar else 1  # noqa: E731
    query = Club.objects.filter(enabled=True)
    if not secret:
        query = query.filter(is_secret=False)
    everything = [row async for row in query.values_list("id", "is_legacy", "featured", "is_secret")]
    rows = [row for row in everything if not row[3]]
    secrets = [(row[0], (FEATURED_WEIGHT if row[2] else 1.0) * boost(row[0])) for row in everything if row[3]]
    if not rows and not secrets:
        return []
    # each pick is a secret club with a 1-in-SECRET_CHANCE roll (like legacy clubs); no secret clubs means a normal pick
    secret_ids = []
    for _ in range(count):
        if secrets and (not rows or random.random() < SECRET_CHANCE):
            index = random.choices(range(len(secrets)), weights=[w for _, w in secrets], k=1)[0]
            secret_ids.append(secrets.pop(index)[0])
    chosen_ids = legacy_sample([(row[0], row[1], (FEATURED_WEIGHT if row[2] else 1.0) * boost(row[0])) for row in rows], count - len(secret_ids), LEGACY_SPAWN_CHANCE) if rows else []
    chosen_ids = chosen_ids + secret_ids
    random.shuffle(chosen_ids)
    found = {club.id: club async for club in Club.objects.filter(id__in=chosen_ids).select_related("family")}
    return [(found[club_id], roll_tier()) for club_id in chosen_ids]


# ---------------------------------------------------------------------------
# Weekly quests
# ---------------------------------------------------------------------------

QUEST_TIER_EMOJI = {"easy": "🟢", "medium": "🟡", "hard": "🔴"}
QUEST_POOL: dict[str, dict] = {}


def _quest(qid: str, tier: str, group: str, title: str, target: int, rule, luck: bool = False, **extra):
    QUEST_POOL[qid] = {
        "id": qid,
        "tier": tier,
        "group": group,
        "title": title,
        "target": target,
        "rule": rule,
        "luck": luck,
        **extra,
    }


def _event(kind: str, test=None, amount=None):
    """A quest rule: counts events of one kind. test(ev, q) filters them, amount(ev, q) says how many to add."""

    def rule(ev, q):
        if ev["kind"] != kind:
            return 0
        if test is not None and not test(ev, q):
            return 0
        return amount(ev, q) if amount is not None else 1

    return rule


def _duel(ev) -> bool:
    return ev["mode"] in ("bot", "friend", "freeplay")


def _distinct(kind: str, field: str):
    """A rule that counts each different value (for example each different club) only once."""

    def rule(ev, q):
        if ev["kind"] != kind:
            return 0
        seen = q["state"].setdefault("seen", [])
        if ev[field] in seen:
            return 0
        seen.append(ev[field])
        return 1

    return rule


def _modes_in_day(ev, q) -> int:
    """Different penalty modes finished on one UK day. The best day so far is what counts."""
    if ev["kind"] != "penalty" or not ev["completed"]:
        return 0
    state = q["state"]
    if state.get("day") != ev["day"]:
        state["day"] = ev["day"]
        state["modes"] = []
    if ev["mode"] not in state["modes"]:
        state["modes"].append(ev["mode"])
    return max(0, len(state["modes"]) - q["progress"])


def _new_family(ev, q) -> int:
    if ev["kind"] != "catch" or not ev["family"]:
        return 0
    seen = q["state"].setdefault("seen", [])
    if ev["family"] in seen:
        return 0
    seen.append(ev["family"])
    return 1


def _keeper_win(ev, q) -> int:
    return 1 if ev["kind"] == "penalty" and ev["mode"] == "keeper" and ev["win"] else 0


def _streak(ev, q) -> int:
    if ev["kind"] != "penalty" or ev["mode"] != "endless":
        return 0
    return max(0, ev["streak"] - q["progress"])


def _fast(tier: str):
    limit = QUEST_SPEED[tier]
    return _event("catch", lambda e, q: e["seconds"] is not None and e["seconds"] < limit)


def _build_quest_pool():
    shiny = lambda e, q: e["tier"] == "shiny"  # noqa: E731
    dirs = lambda e, q: {"left", "middle", "right"} <= set(e["dirs"])  # noqa: E731

    # ---- easy
    _quest("catch25", "easy", "catch", "Catch {target} clubs", 25, _event("catch"))
    _quest("hard3", "easy", "hardmode", "Win {target} rounds of /guess piece", 3, _event("catch", lambda e, q: e.get("mode") == "piece"))
    _quest("gclub5", "easy", "guessclub", "Win {target} rounds of /guess club", 5, _event("catch", lambda e, q: e.get("mode") == "club"))
    _quest("sil3", "easy", "silhouette", "Win {target} rounds of /guess silhouette", 3, _event("catch", lambda e, q: e.get("mode") == "silhouette"))
    _quest("zoom3", "easy", "zoom", "Win {target} rounds of /guess zoom", 3, _event("catch", lambda e, q: e.get("mode") == "zoom"))
    _quest("scr3", "easy", "scramble", "Win {target} rounds of /guess scramble", 3, _event("catch", lambda e, q: e.get("mode") == "scramble"))
    _quest("twin", "easy", "round", "Catch both clubs in a twin round", 1, _event("round", lambda e, q: e["size"] >= 2 and e["caught"] == 2))
    _quest("legacy2", "easy", "legacy", "Catch {target} legacy clubs", 2, _event("catch", lambda e, q: e["legacy"]))
    _quest("daily3", "easy", "daily", "Claim /earncoins daily {target} times", 3, _event("daily"))
    _quest("buy2", "easy", "buy", "Buy {target} club packs", 2, _event("buy_pack", amount=lambda e, q: e["n"]))
    _quest("playbot5", "easy", "botwin", "Play {target} games of /penalty bot", 5, _event("penalty", lambda e, q: e["mode"] == "bot" and e["completed"]))
    _quest("winlong1", "easy", "longwin", "Win a long game of /penalty bot", 1, _event("penalty", lambda e, q: e["mode"] == "bot" and e["long"] and e["win"]))
    _quest("puzzle1", "easy", "puzzle", "Win a puzzle with /club puzzle", 1, _event("puzzle", lambda e, q: e["win"]), hidden=True)  # old version (kept so saved quests still work)
    _quest("puzzle_e3", "easy", "puzzle", "Win {target} puzzles with /club puzzle", 3, _event("puzzle", lambda e, q: e["win"]))
    _quest("derby_play1", "easy", "derby", "Play 1 Derby Clash game with /derbyclash standard", 1, _event("derby"))
    _quest("season1", "easy", "season", "Play {target} Season game with /season matchday", 1, _event("season"))
    _quest("odyssey_play1", "easy", "derby_odyssey", "Play 1 Derby Clash Odyssey with /derbyclash odyssey", 1, _event("odyssey_start"))
    _quest("roulette_play1", "easy", "derby_roulette", "Play 1 Derby Clash game with /derbyclash roulette", 1, _event("derby", lambda e, q: bool(e.get("roulette"))))
    _quest("scout1", "easy", "scout", "Finish a scouting mission with /club scout", 1, _event("scout"))
    _quest("findclub1", "easy", "findclub", "Find a club with /find club (open a box with a club in it)", 1, _event("find"))
    _quest("redcardplay1", "easy", "redcard", "Play a Red Card Run with /redcard run (a red card counts too)", 1, _event("redcard_play"))
    # The old cash-out quest: no longer handed out (replaced by the play quest), but kept so quests players already have still work.
    _quest("redcard1", "easy", "redcard", "Cash out a Red Card Run with /redcard run", 1, _event("redcard"), hidden=True)
    _quest("auctionbid1", "easy", "auctionbid", "Place a bid on an auction with /auction bid", 1, _event("auction_bid"))
    _quest("blur3", "easy", "blur", "Win {target} rounds of /guess blur", 3, _event("catch", lambda e, q: e.get("mode") == "blur"))
    _quest("palette3", "easy", "palette", "Win {target} rounds of /guess palette", 3, _event("catch", lambda e, q: e.get("mode") == "palette"))
    _quest("auctionlist1", "easy", "auction", "List a club for auction with /auction sell", 1, _event("auction_list"))
    _quest("bank500", "easy", "bankdeposit", "Deposit {target} coins in the bank with /bank deposit", 500, _event("bank_deposit", amount=lambda e, q: e["amount"]))
    _quest("bank1000", "medium", "bankdeposit", "Deposit {target} coins in the bank with /bank deposit", 1000, _event("bank_deposit", amount=lambda e, q: e["amount"]))
    _quest("bank5000", "hard", "bankdeposit", "Deposit {target} coins in the bank with /bank deposit", 5000, _event("bank_deposit", amount=lambda e, q: e["amount"]))
    _quest("qmplay1", "easy", "qmplay", "Play a quick match with /club quickmatch (any mode, a draw or a loss counts too)", 1, _event("quickmatch"))
    _quest("qmwin1", "easy", "qmwin", "Win a quick match with /club quickmatch (any mode)", 1, _event("quickmatch", lambda e, q: e["win"]))
    _quest("frag1", "easy", "fragment", "Find a league logo fragment", 1, _event("fragment"), luck=True, needs="fragments")
    # Old win-a-bot-game quests: no longer handed out, but kept so quests players already have still work.
    _quest("winbot1", "easy", "botwin", "Win a game of /penalty bot", 1, _event("penalty", lambda e, q: e["mode"] == "bot" and e["win"]), hidden=True)
    _quest("winfriend1", "easy", "friendwin", "Win a game of /penalty friend", 1, _event("penalty", lambda e, q: e["mode"] == "friend" and e["win"]))
    _quest("freeplay1", "easy", "freeplay", "Play {target} game of /penalty freeplay", 1, _event("penalty", lambda e, q: e["mode"] == "freeplay" and e["completed"]))
    _quest("shiny2", "easy", "shiny", "Catch {target} shiny clubs", 2, _event("catch", shiny))
    _quest("shiny1", "easy", "shiny", "Catch a shiny club", 1, _event("catch", shiny))
    for name in FAMILY_QUEST_GROUPS:
        _quest(
            f"fam5_{name.lower()}", "easy", "family", "Catch {target} clubs from {family}", 5,
            _event("catch", lambda e, q, name=name: e["family"] == name), family=name,
        )
    _quest("featured1", "easy", "featured", "Catch a featured club", 1, _event("catch", lambda e, q: e["featured"]))
    _quest("album", "easy", "cosmetic", "Name your album with /club title", 1, _event("album"))
    _quest("frame", "easy", "cosmetic", "Change your showcase frame", 1, _event("frame"))
    _quest("theme", "easy", "cosmetic", "Change your gallery theme", 1, _event("theme"))
    _quest("new5", "easy", "new", "Catch {target} clubs you don't own yet", 5, _event("catch", lambda e, q: e["new"]), needs="unowned")
    _quest("speed5", "easy", "speed", "Catch a club in under {seconds} seconds", 1, _fast("easy"), seconds=QUEST_SPEED["easy"])
    _quest("allfam", "easy", "allfamilies", "Catch a club from each of the {target} families", len(FAMILY_QUEST_GROUPS), _new_family, needs="families")
    _quest("perfect_any", "easy", "perfect", "Score all 5 kicks in a penalty shootout", 1, _event("penalty", lambda e, q: _duel(e) and e["perfect"]))
    _quest("favnew", "easy", "favourite", "Favourite a new club", 1, _event("favourite_new"))
    _quest("comeback", "easy", "comeback", "Win a penalty shootout after missing your first kick", 1, _event("penalty", lambda e, q: _duel(e) and e["win"] and e["first_missed"]))
    _quest("dailypack2", "easy", "dailypack", "Claim /clubpack daily {target} times", 2, _event("daily_pack"))
    _quest("info3", "easy", "info", "Check /club info on {target} different clubs", 3, _distinct("info", "club_id"))
    _quest("modes3", "easy", "modes", "Play {target} different penalty modes in one day", 3, _modes_in_day)
    _quest("spend250", "easy", "spend", "Spend {target} coins in /club shop", 250, _event("shop_spend", amount=lambda e, q: e["amount"]))
    _quest("goals20", "easy", "goals", "Score {target} goals across all penalty modes", 20, _event("penalty", amount=lambda e, q: e["goals"]))
    _quest("panenka_e", "easy", "panenka", "Score a Panenka in any penalty mode", 1, _event("penalty", amount=lambda e, q: e["panenkas"]))
    _quest("gkwin1", "easy", "keeperwin", "Win a game of /penalty goalkeeper", 1, _keeper_win)
    _quest("gksaves2", "easy", "keepersaves", "Make {target} saves in /penalty goalkeeper", 2, _event("penalty", lambda e, q: e["mode"] == "keeper", amount=lambda e, q: e["saves"]))
    _quest("fingertip1", "easy", "keepersaves", "Make a fingertip save in /penalty goalkeeper", 1, _event("penalty", lambda e, q: e["mode"] == "keeper", amount=lambda e, q: e["fingertips"]), luck=True)
    _quest("buyticket1", "easy", "lottery", "Buy a lottery ticket", 1, _event("buy_ticket", lambda e, q: not e["gold"], amount=lambda e, q: e["n"]))
    _quest("buygold1", "easy", "lottery", "Buy a gold lottery ticket", 1, _event("buy_ticket", lambda e, q: e["gold"], amount=lambda e, q: e["n"]))

    # ---- medium
    _quest("catch50", "medium", "catch", "Catch {target} clubs", 50, _event("catch"))
    _quest("endless3", "easy", "endless", "Score {target} in a row in /penalty endless", 3, _streak)
    _quest("endless5", "medium", "endless", "Score {target} in a row in /penalty endless", 5, _streak)
    _quest("hard10", "medium", "hardmode", "Win {target} rounds of /guess piece", 10, _event("catch", lambda e, q: e.get("mode") == "piece"))
    _quest("gclub25", "medium", "guessclub", "Win {target} rounds of /guess club", 25, _event("catch", lambda e, q: e.get("mode") == "club"))
    _quest("palette10", "medium", "palette", "Win {target} rounds of /guess palette", 10, _event("catch", lambda e, q: e.get("mode") == "palette"))
    _quest("sil10", "medium", "silhouette", "Win {target} rounds of /guess silhouette", 10, _event("catch", lambda e, q: e.get("mode") == "silhouette"))
    _quest("zoom10", "medium", "zoom", "Win {target} rounds of /guess zoom", 10, _event("catch", lambda e, q: e.get("mode") == "zoom"))
    _quest("scr10", "medium", "scramble", "Win {target} rounds of /guess scramble", 10, _event("catch", lambda e, q: e.get("mode") == "scramble"))
    for name in FAMILY_QUEST_GROUPS:
        _quest(
            f"fam10_{name.lower()}", "medium", "family", "Catch {target} clubs from {family}", 10,
            _event("catch", lambda e, q, name=name: e["family"] == name), family=name,
        )
    _quest("legacy5", "medium", "legacy", "Catch {target} legacy clubs", 5, _event("catch", lambda e, q: e["legacy"]))
    _quest("featured5", "medium", "featured", "Catch {target} featured clubs", 5, _event("catch", lambda e, q: e["featured"]))
    _quest("shiny1m", "medium", "shiny", "Catch a shiny club", 1, _event("catch", shiny), luck=True)
    _quest("legacy1m", "medium", "legacy", "Catch a legacy club", 1, _event("catch", lambda e, q: e["legacy"]))
    _quest("shiny5", "medium", "shiny", "Catch {target} shiny clubs", 5, _event("catch", shiny), luck=True)
    _quest("rankup_shiny", "medium", "rankup", "Rank up a club to shiny", 1, _event("rankup", lambda e, q: e["tier"] == "shiny"))
    _quest("prismatic1", "medium", "prismatic", "Catch a prismatic club", 1, _event("catch", lambda e, q: e["tier"] == "prismatic"), luck=True)
    _quest("winbot10m", "medium", "botwin", "Win {target} games of /penalty bot", 10, _event("penalty", lambda e, q: e["mode"] == "bot" and e["win"]))
    _quest("winlong5", "medium", "longwin", "Win {target} long games of /penalty bot", 5, _event("penalty", lambda e, q: e["mode"] == "bot" and e["long"] and e["win"]))
    _quest("puzzle3", "medium", "puzzle", "Win {target} puzzles with /club puzzle", 3, _event("puzzle", lambda e, q: e["win"]), hidden=True)
    _quest("puzzle_m5", "medium", "puzzle", "Win {target} puzzles with /club puzzle", 5, _event("puzzle", lambda e, q: e["win"]))
    _quest("frag2", "medium", "fragment", "Find {target} league logo fragments", 2, _event("fragment"), luck=True, needs="fragments")
    _quest("winbot3", "medium", "botwin", "Win {target} games of /penalty bot", 3, _event("penalty", lambda e, q: e["mode"] == "bot" and e["win"]), hidden=True)
    _quest("freeplaywin5", "medium", "freeplay", "Win {target} games of /penalty freeplay", 5, _event("penalty", lambda e, q: e["mode"] == "freeplay" and e["win"]))
    _quest("winfriend3", "medium", "friendwin", "Win {target} games of /penalty friend", 3, _event("penalty", lambda e, q: e["mode"] == "friend" and e["win"]))
    _quest("daily5", "medium", "daily", "Claim /earncoins daily {target} times", 5, _event("daily"))
    _quest("panenka_m", "medium", "panenka", "Score {target} Panenkas in any penalty mode", 3, _event("penalty", amount=lambda e, q: e["panenkas"]), luck=True)
    # Old Panenka quests: no longer handed out, but kept so quests players already have still work.
    _quest("panenka1", "medium", "panenka", "Score a Panenka in any penalty mode", 1, _event("penalty", amount=lambda e, q: e["panenkas"]), hidden=True)
    _quest("new15", "medium", "new", "Catch {target} clubs you don't own yet", 15, _event("catch", lambda e, q: e["new"]), needs="unowned")
    _quest("speed4", "medium", "speed", "Catch a club in under {seconds} seconds", 1, _fast("medium"), seconds=QUEST_SPEED["medium"])
    _quest("perfect_friend", "medium", "perfect", "Score all 5 kicks in a /penalty friend match", 1, _event("penalty", lambda e, q: e["mode"] == "friend" and e["perfect"]))
    _quest("shiny_legacy", "hard", "shiny", "Catch a shiny legacy club", 1, _event("catch", lambda e, q: e["tier"] == "shiny" and e["legacy"]), luck=True)
    _quest("directions", "medium", "directions", "Score left, middle and right in one penalty game", 1, _event("penalty", dirs))
    _quest("dailypack5", "medium", "dailypack", "Claim /clubpack daily {target} times", 5, _event("daily_pack"))
    _quest("gkwin3", "medium", "keeperwin", "Win {target} games of /penalty goalkeeper", 3, _keeper_win)
    _quest("scoutgold1", "medium", "goldscout", "Finish a gold scouting mission with /club scout (Gold)", 1, _event("scout", lambda e, q: e["gold"]))
    _quest("scout3", "medium", "scoutmany", "Finish {target} scouting missions (any mode)", 3, _event("scout"))
    _quest("auctionwin1", "medium", "auctionwin", "Win an auction with /auction", 1, _event("auction_won"))
    _quest("redcardcash3", "medium", "redcardmany", "Cash out {target} Red Card Runs (any mode)", 3, _event("redcard"))
    _quest("blur10", "medium", "blur", "Win {target} rounds of /guess blur", 10, _event("catch", lambda e, q: e.get("mode") == "blur"))
    _quest("redcardx1", "medium", "redcardx", "Cash out an extreme Red Card Run (choose Extreme in /redcard run)", 1, _event("redcard", lambda e, q: e["extreme"]))
    _quest("qmwin3", "medium", "qmwinmany", "Win {target} quick matches (any mode, draws don't count)", 3, _event("quickmatch", lambda e, q: e["win"]))
    _quest("season3", "medium", "season", "Play {target} Season games with /season matchday", 3, _event("season"))
    _quest("derby_win3", "medium", "derby", "Win {target} Derby Clash games (any difficulty)", 3, _event("derby", lambda e, q: e["win"] and e["mode"] != "friend"))
    _quest("derby_friend1", "medium", "derby", "Win 1 Derby Clash game against a friend with /derbyclash standard", 1, _event("derby", lambda e, q: e["win"] and e["mode"] == "friend"))
    _quest("roulette_win3", "medium", "derby_roulette", "Win {target} Derby Clash games with /derbyclash roulette", 3, _event("derby", lambda e, q: e["win"] and bool(e.get("roulette"))))
    _quest("hardpuzzle1", "medium", "hardpuzzle", "Win a hard puzzle with /club puzzle-hard", 1, _event("puzzle", lambda e, q: e["win"] and e.get("hard")), hidden=True)
    _quest("hardpuzzle_e1", "easy", "hardpuzzle", "Win a hard puzzle with /club puzzle-hard", 1, _event("puzzle", lambda e, q: e["win"] and e.get("hard")))
    _quest("hardpuzzle_m2", "medium", "hardpuzzle", "Win {target} hard puzzles with /club puzzle-hard", 2, _event("puzzle", lambda e, q: e["win"] and e.get("hard")))
    _quest("buyticket5", "medium", "lottery", "Buy {target} lottery tickets", 5, _event("buy_ticket", lambda e, q: not e["gold"], amount=lambda e, q: e["n"]))

    # ---- hard
    _quest("findprism1", "hard", "findprism", "Find a prismatic club with /find club (open the prismatic box and don't lose it to the bomb)", 1, _event("find", lambda e, q: bool(e.get("prismatic"))), luck=True)
    _quest("auctionsell1000", "hard", "auctionsell", f"Sell a club for {AUCTION_SELL_QUEST_PRICE:,}+ coins with /auction sell", 1, _event("auction_sold", lambda e, q: e["price"] >= AUCTION_SELL_QUEST_PRICE))
    _quest("scoutgoldwin1", "hard", "goldscoutwin", "Complete a successful gold scouting mission with /club scout (Gold)", 1, _event("scout", lambda e, q: e["gold"] and e["success"]))
    _quest("rankup_prismatic", "hard", "rankup", "Rank up a club to prismatic", 1, _event("rankup", lambda e, q: e["tier"] == "prismatic"))
    _quest("cosmic1", "hard", "cosmic", "Catch a cosmic club", 1, _event("catch", lambda e, q: e["tier"] == "cosmic"), luck=True)
    _quest("secret1", "hard", "secret", "Catch a secret club (from a spawn or a guess game)", 1, _event("catch", lambda e, q: bool(e.get("secret"))), luck=True)
    _quest("daily6", "hard", "daily", "Claim /earncoins daily {target} times", 6, _event("daily"))
    _quest("catch100", "hard", "catch", "Catch {target} clubs", 100, _event("catch"))
    _quest("hard25", "hard", "hardmode", "Win {target} rounds of /guess piece", 25, _event("catch", lambda e, q: e.get("mode") == "piece"))
    _quest("gclub75", "hard", "guessclub", "Win {target} rounds of /guess club", 75, _event("catch", lambda e, q: e.get("mode") == "club"))
    _quest("blur25", "hard", "blur", "Win {target} rounds of /guess blur", 25, _event("catch", lambda e, q: e.get("mode") == "blur"))
    _quest("palette25", "hard", "palette", "Win {target} rounds of /guess palette", 25, _event("catch", lambda e, q: e.get("mode") == "palette"))
    _quest("sil25", "hard", "silhouette", "Win {target} rounds of /guess silhouette", 25, _event("catch", lambda e, q: e.get("mode") == "silhouette"))
    _quest("zoom25", "hard", "zoom", "Win {target} rounds of /guess zoom", 25, _event("catch", lambda e, q: e.get("mode") == "zoom"))
    _quest("scr25", "hard", "scramble", "Win {target} rounds of /guess scramble", 25, _event("catch", lambda e, q: e.get("mode") == "scramble"))
    for name in FAMILY_QUEST_GROUPS:
        amount = 25 if name == "Other" else 20
        _quest(
            f"fam{amount}_{name.lower()}", "hard", "family", "Catch {target} clubs from {family}", amount,
            _event("catch", lambda e, q, name=name: e["family"] == name), family=name,
        )
    # The old "20 from other clubs" quest: no longer handed out, but kept so quests players already have still work.
    _quest(
        "fam20_other", "hard", "family", "Catch {target} clubs from {family}", 20,
        _event("catch", lambda e, q: e["family"] == "Other"), family="Other", hidden=True,
    )
    _quest("prismatic2", "hard", "prismatic", "Catch {target} prismatic clubs", 2, _event("catch", lambda e, q: e["tier"] == "prismatic"), luck=True)
    _quest("shiny10", "hard", "shiny", "Catch {target} shiny clubs", 10, _event("catch", shiny), luck=True)
    _quest("winbot25", "hard", "botwin", "Win {target} games of /penalty bot", 25, _event("penalty", lambda e, q: e["mode"] == "bot" and e["win"]))
    _quest("winlong15", "hard", "longwin", "Win {target} long games of /penalty bot", 15, _event("penalty", lambda e, q: e["mode"] == "bot" and e["long"] and e["win"]))
    _quest("perfect_long", "hard", "longperfect", "Score all 10 kicks in a long /penalty bot game", 1, _event("penalty", lambda e, q: e["perfect_long"]))
    _quest("puzzle5", "hard", "puzzle", "Win {target} puzzles with /club puzzle", 5, _event("puzzle", lambda e, q: e["win"]), hidden=True)
    _quest("puzzle_h10", "hard", "puzzle", "Win {target} puzzles with /club puzzle", 10, _event("puzzle", lambda e, q: e["win"]))
    _quest("frag3", "hard", "fragment", "Find {target} league logo fragments", 3, _event("fragment"), luck=True, needs="fragments")
    _quest("winbot10", "hard", "botwin", "Win {target} games of /penalty bot", 10, _event("penalty", lambda e, q: e["mode"] == "bot" and e["win"]), hidden=True)
    _quest("winfriend5", "hard", "friendwin", "Win {target} games of /penalty friend", 5, _event("penalty", lambda e, q: e["mode"] == "friend" and e["win"]))
    _quest("endless10h", "hard", "endless", "Score {target} in a row in /penalty endless", 10, _streak)
    _quest("freeplaywin10h", "hard", "freeplay", "Win {target} games of /penalty freeplay", 10, _event("penalty", lambda e, q: e["mode"] == "freeplay" and e["win"]))
    _quest("panenka_h", "hard", "panenka", "Score {target} Panenkas in any penalty mode", 15, _event("penalty", amount=lambda e, q: e["panenkas"]), luck=True)
    _quest("panenka5", "hard", "panenka", "Score {target} Panenkas in any penalty mode", 5, _event("penalty", amount=lambda e, q: e["panenkas"]), luck=True, hidden=True)
    _quest("triple3", "hard", "round", "Catch all 3 clubs in a triple round", 1, _event("round", lambda e, q: e["size"] == 3 and e["caught"] == 3), luck=True)
    _quest("legacy10", "hard", "legacy", "Catch {target} legacy clubs", 10, _event("catch", lambda e, q: e["legacy"]))
    _quest("new25", "hard", "new", "Catch {target} clubs you don't own yet", 25, _event("catch", lambda e, q: e["new"]), needs="unowned")
    _quest("speed3", "hard", "speed", "Catch a club in under {seconds} seconds", 1, _fast("hard"), seconds=QUEST_SPEED["hard"])
    _quest("rankup5", "hard", "rankup", "Rank up {target} clubs to shiny", 5, _event("rankup", lambda e, q: e["tier"] == "shiny"))
    _quest("gkwin5", "hard", "keeperwin", "Win {target} games of /penalty goalkeeper", 5, _keeper_win)
    _quest("scout10", "hard", "scoutmany", "Finish {target} scouting missions (any mode)", 10, _event("scout"))
    _quest("qmwin10", "hard", "qmwinmany", "Win {target} quick matches (any mode, draws don't count)", 10, _event("quickmatch", lambda e, q: e["win"]))
    _quest("season5", "hard", "season", "Play {target} Season games with /season matchday", 5, _event("season"))
    _quest("derby_extreme1", "hard", "derby", "Win 1 Extreme Derby Clash game", 1, _event("derby", lambda e, q: e["win"] and e["mode"] == "extreme"))
    _quest("hardpuzzle5", "hard", "hardpuzzle", "Win {target} hard puzzles with /club puzzle-hard", 5, _event("puzzle", lambda e, q: e["win"] and e.get("hard")), hidden=True)
    _quest("hardpuzzle_h5", "hard", "hardpuzzle", "Win {target} hard puzzles with /club puzzle-hard", 5, _event("puzzle", lambda e, q: e["win"] and e.get("hard")))

    # ---- quests that are only handed out as daily quests
    _quest("dclaim", "easy", "daily", "Claim your /earncoins daily", 1, _event("daily"), daily_only=True)
    _quest("dclaimpack", "easy", "dailypack", "Claim your /clubpack daily", 1, _event("daily_pack"), daily_only=True)
    _quest("dcatch5", "easy", "catch", "Catch {target} clubs", 5, _event("catch"), daily_only=True)
    _quest("dcatch15", "medium", "catch", "Catch {target} clubs", 15, _event("catch"), daily_only=True)
    _quest("dclaimpick", "easy", "dailypick", "Claim your /picks daily", 1, _event("pick", lambda e, q: e["pick"] == "daily"), daily_only=True)

    # ---- bingo and picks (the bingo ones are only handed out to players who have opened their bingo card)
    _quest("agentbuy1", "hard", "agent", "Buy 1 item from the Transfer Agent", 1, _event("agent_buy"), luck=True, needs="agent")  # luck: his stock can run out
    _quest("bingotick1", "easy", "bingotick", "Tick {target} tile on your bingo card", 1, _event("bingo", amount=lambda e, q: e["ticks"]), needs="bingo")
    _quest("bingotick3", "medium", "bingotick", "Tick {target} tiles on your bingo card", 3, _event("bingo", amount=lambda e, q: e["ticks"]), needs="bingo")
    _quest("bingotick5", "hard", "bingotick", "Tick {target} tiles on your bingo card", 5, _event("bingo", amount=lambda e, q: e["ticks"]), needs="bingo")
    _quest("bingoline1", "medium", "bingoline", "Finish {target} row or column on your bingo card", 1, _event("bingo", amount=lambda e, q: e["lines"]), needs="bingo")
    _quest("bingoline3", "hard", "bingoline", "Finish {target} rows or columns on your bingo card", 3, _event("bingo", amount=lambda e, q: e["lines"]), needs="bingo")
    _quest("pickshiny1", "hard", "pickshiny", "Get a shiny club from /picks", 1, _event("pick", lambda e, q: e["tier"] in ("shiny", "prismatic")))
    _quest("bountysac1", "medium", "bountysac", "Sacrifice {target} club in a bounty", 1, _event("bounty_sacrifice"))
    _quest("marketbuy1", "hard", "marketbuy", "Buy {target} club from the Dark Void Market", 1, _event("market_buy"))
    _quest("marathon1", "easy", "marathon", "Do /guess marathon {target} time", 1, _event("marathon"), needs="marathon")
    _quest("marathon3", "medium", "marathon", "Do /guess marathon {target} times", 3, _event("marathon"), needs="marathon")
    _quest("marathon_perfect3", "hard", "marathon", "Get all 10 clubs right in /guess marathon {target} times", 3, _event("marathon", lambda e, q: e["perfect"]), needs="marathon")


_build_quest_pool()

# The quests that can be a daily quest: things you can really do in one day (nothing with a long cooldown or a big target).
DAILY_POOL = {
    # easy
    "dclaim", "dclaimpack", "dclaimpick", "dcatch5", "hard3", "twin", "puzzle_e3", "hardpuzzle_e1", "winbot1", "freeplay1", "endless3", "featured1", "spend250", "goals20",
    "playbot5", "gkwin1", "gksaves2", "buyticket1", "new5", "speed5", "perfect_any", "modes3", "winlong1", "palette3", "derby_play1", "odyssey_play1", "roulette_play1", "marathon1",
    # medium
    "bank500", "bank1000", "dcatch15", "derby_win3", "derby_friend1", "roulette_win3", "endless5", "rankup_shiny", "hardpuzzle_m2", "directions", "speed4", "perfect_friend", "buyticket5", "winbot3", "marathon3",
}


def _last_sunday(year: int, month: int) -> date:
    day = date(year, month, 31)
    return day - timedelta(days=(day.weekday() + 1) % 7)


def uk_offset(moment: datetime) -> timedelta:
    """UK time is UTC+1 from the last Sunday of March to the last Sunday of October, otherwise UTC."""
    year = moment.year
    start = datetime(year, 3, _last_sunday(year, 3).day, 1, tzinfo=dt_timezone.utc)
    end = datetime(year, 10, _last_sunday(year, 10).day, 1, tzinfo=dt_timezone.utc)
    return timedelta(hours=1) if start <= moment < end else timedelta(0)


def quest_week(now: datetime | None = None):
    """(week key, reset time). A week runs from Monday 00:00 to the next Monday 00:00, UK time."""
    now = now or timezone.now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt_timezone.utc)
    local = now + uk_offset(now)
    monday = local.date() - timedelta(days=local.weekday())
    following = monday + timedelta(days=7)
    probe = datetime(following.year, following.month, following.day, 12, tzinfo=dt_timezone.utc)
    reset = datetime(following.year, following.month, following.day, tzinfo=dt_timezone.utc) - uk_offset(probe)
    return monday.isoformat(), reset


def uk_today(now: datetime | None = None) -> str:
    """Today's date in UK time (it changes at UK midnight)."""
    now = now or timezone.now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt_timezone.utc)
    return (now + uk_offset(now)).date().isoformat()


def family_group(club) -> str | None:
    """Which of the quest groups (Italy, England, ..., Other) a club belongs to."""
    if club.family_id is None:
        return "Other"
    try:
        name = (club.family.name or "").lower()
    except Exception:
        return None
    if is_other_name(name):
        return "Other"
    for group in FAMILY_QUEST_GROUPS:
        if group != "Other" and name.startswith(group.lower()):
            return group
    return None


def catch_event(club: Club, tier: str, is_new: bool, hard: bool, seconds: float | None, blur: bool = False, palette: bool = False, mode: str = "") -> dict:
    return {
        "kind": "catch",
        "mode": mode,  # which /guess mode it came from: club, piece, blur, palette, silhouette, zoom or scramble ("" for anything else)
        "hard": hard,
        "blur": blur,
        "palette": palette,
        "tier": tier,
        "legacy": bool(club.is_legacy),
        "featured": bool(club.featured),
        "secret": bool(club.is_secret),
        "new": bool(is_new),
        "family": family_group(club),
        "seconds": seconds,
        "xp": club_xp(bool(club.is_legacy), tier),
    }


def answer_seconds(interaction: discord.Interaction, message) -> float | None:
    """How long after the round appeared the answer was submitted, by Discord's own timestamps."""
    try:
        source = interaction.message or message
        return max(0.0, (interaction.created_at - source.created_at).total_seconds())
    except Exception:
        return None


async def quest_eligibility(player: Player, daily: bool = False) -> set[str]:
    """Which quests this player can be given (for example, no 'catch 25 new clubs' when they own nearly everything)."""
    clubs = [row async for row in Club.objects.filter(enabled=True, is_secret=False).values_list("id", "family_id", "family__name")]
    owned = {
        club_id
        async for club_id in ClubOwnership.objects.filter(player=player, club__enabled=True).values_list("club_id", flat=True)
    }
    sizes = {name: 0 for name in FAMILY_QUEST_GROUPS}
    for _club_id, family_id, family_name in clubs:
        if family_id is None or is_other_name(family_name):
            sizes["Other"] += 1
            continue
        lowered = (family_name or "").lower()
        for name in FAMILY_QUEST_GROUPS:
            if name != "Other" and lowered.startswith(name.lower()):
                sizes[name] += 1
                break
    unowned = len(clubs) - len(owned & {row[0] for row in clubs})
    have = get_fragments(player.extra_data)
    fragments_left = sum(FRAGMENT_COUNT - len(have.get(logo.id, [])) for logo in await load_logos())

    try:
        has_bingo = await load_sibling("bingo").has_card(player)
    except Exception:
        log.exception("Could not check for a bingo card")
        has_bingo = False

    try:
        has_agent = await load_sibling("agent").is_active()
    except Exception:
        log.exception("Could not check for the Transfer Agent")
        has_agent = False

    allowed = set()
    for qid, spec in QUEST_POOL.items():
        if daily:
            if qid not in DAILY_POOL:
                continue
        elif spec.get("hidden") or spec.get("daily_only"):
            continue
        if spec.get("needs") == "unowned" and unowned < spec["target"] + 5:
            continue
        if spec.get("needs") == "families" and any(size == 0 for size in sizes.values()):
            continue
        if spec.get("needs") == "marathon" and len(clubs) < 10:  # a marathon needs 10 different clubs
            continue
        if spec.get("needs") == "fragments" and fragments_left < spec["target"]:
            continue
        if spec.get("needs") == "bingo" and not has_bingo:
            continue
        if spec.get("needs") == "agent" and not has_agent:
            continue
        if spec.get("family") and sizes[spec["family"]] < 10:
            continue
        allowed.add(qid)
    return allowed


def make_quest_entry(qid: str) -> dict:
    spec = QUEST_POOL[qid]
    return {"id": qid, "tier": spec["tier"], "target": spec["target"], "progress": 0, "claimed": False, "state": {}}


def choose_quests(rng: random.Random, allowed: set[str], counts=QUEST_COUNTS) -> list[str]:
    """Pick a set of quests (a week's: 4 easy, 3 medium, 3 hard). No two share a group, and at most one is luck based."""
    chosen: list[str] = []
    groups: set[str] = set()
    luck = False
    for tier, amount in counts:
        pool = sorted(qid for qid in allowed if QUEST_POOL[qid]["tier"] == tier)
        rng.shuffle(pool)
        taken = 0
        for qid in pool:
            spec = QUEST_POOL[qid]
            if spec["group"] in groups or (spec["luck"] and luck):
                continue
            chosen.append(qid)
            groups.add(spec["group"])
            luck = luck or spec["luck"]
            taken += 1
            if taken >= amount:
                break
        if taken < amount:  # very small pools: relax the rules rather than give fewer quests
            for qid in pool:
                if qid not in chosen and taken < amount:
                    chosen.append(qid)
                    taken += 1
    return chosen


async def new_quest_week(player: Player, week: str) -> dict:
    allowed = await quest_eligibility(player)
    rng = random.Random(f"{player.discord_id}:{week}")
    return {
        "week": week,
        "quests": [make_quest_entry(qid) for qid in choose_quests(rng, allowed)],
        "rerolls": 0,
        "bonus": False,
    }


async def current_quests(player: Player):
    """This week's quests for a player. Returns (state, created). The caller saves when created is True."""
    state = (player.extra_data or {}).get(QUESTS_KEY)
    week, _reset = quest_week()
    if isinstance(state, dict) and state.get("week") == week and isinstance(state.get("quests"), list):
        if any(retired_unfinished(q) for q in state["quests"]):
            return await swap_retired_quests(player, state), True
        return state, False
    return await new_quest_week(player, week), True


def retired_unfinished(q) -> bool:
    """A saved quest that no longer exists (it was removed from the game) and wasn't finished."""
    return (
        isinstance(q, dict)
        and q.get("id") not in QUEST_POOL
        and not q.get("claimed")
        and q.get("progress", 0) < q.get("target", 1)
    )


async def swap_retired_quests(player: Player, state: dict) -> dict:
    """Replace unfinished quests that were removed from the game with another quest of the same level."""
    allowed = await quest_eligibility(player)
    state = dict(state)
    quests = list(state["quests"])
    for index, q in enumerate(quests):
        if not retired_unfinished(q):
            continue
        others = [item for position, item in enumerate(quests) if position != index]
        taken = {item.get("id") for item in others}
        groups = {QUEST_POOL[item["id"]]["group"] for item in others if item.get("id") in QUEST_POOL}
        luck = any(QUEST_POOL[item["id"]]["luck"] for item in others if item.get("id") in QUEST_POOL)
        tier_pool = sorted(qid for qid in allowed if QUEST_POOL[qid]["tier"] == q.get("tier") and qid not in taken)
        options = [qid for qid in tier_pool if QUEST_POOL[qid]["group"] not in groups and not (QUEST_POOL[qid]["luck"] and luck)]
        options = options or tier_pool  # very small pools: relax the rules rather than keep a dead quest
        if not options:
            continue
        rng = random.Random(f"{player.discord_id}:{state.get('week')}:retired:{index}")
        quests[index] = make_quest_entry(rng.choice(options))
    state["quests"] = quests
    return state


async def save_quests(player: Player, state: dict):
    data = dict(player.extra_data or {})
    data[QUESTS_KEY] = state
    player.extra_data = data
    await player.asave(update_fields=["extra_data"])


async def new_daily_quests(player: Player, day: str) -> dict:
    allowed = await quest_eligibility(player, daily=True)
    rng = random.Random(f"{player.discord_id}:{day}:daily")
    return {
        "day": day,
        "quests": [make_quest_entry(qid) for qid in choose_quests(rng, allowed, DAILY_QUEST_COUNTS)],
        "bonus": False,
    }


async def current_daily(player: Player):
    """Today's daily quests for a player (the day changes at UK midnight). Returns (state, created). The caller saves when created is True."""
    state = (player.extra_data or {}).get(DAILY_QUESTS_KEY)
    day = uk_today()
    if isinstance(state, dict) and state.get("day") == day and isinstance(state.get("quests"), list):
        return state, False
    return await new_daily_quests(player, day), True


async def save_daily(player: Player, state: dict):
    data = dict(player.extra_data or {})
    data[DAILY_QUESTS_KEY] = state
    player.extra_data = data
    await player.asave(update_fields=["extra_data"])


def apply_quest_event(state: dict, ev: dict) -> bool:
    changed = False
    for q in state["quests"]:
        spec = QUEST_POOL.get(q["id"])
        if spec is None or q["progress"] >= q["target"]:
            continue
        before = repr(q["state"])
        try:
            gain = spec["rule"](ev, q)
        except Exception:
            log.exception("Quest rule failed for %s", q["id"])
            continue
        if repr(q["state"]) != before:
            changed = True
        if gain and gain > 0:
            q["progress"] = min(q["target"], q["progress"] + int(gain))
            changed = True
    return changed


def puzzle_frame_earned(stats: dict) -> bool:
    """Puzzle master: FRAME_PUZZLE_WINS puzzle wins, or kept from the old rule (FRAME_PUZZLE_OLD wins before the rule changed).
    A player whose counter has no marker yet had it from before the change (update_stats writes the marker on the first win after it)."""
    wins = int(stats.get("puzzle_wins", 0) or 0)
    if wins >= FRAME_PUZZLE_WINS:
        return True
    marker = stats.get("puzzle_old")
    if marker is None:
        return wins >= FRAME_PUZZLE_OLD
    return bool(marker)


def update_stats(stats: dict, ev: dict) -> bool:
    """Lifetime counters that unlock frames. Returns True if something changed."""
    kind = ev["kind"]
    if kind == "penalty" and ev["mode"] == "bot" and ev["win"]:
        stats["bot_wins"] = int(stats.get("bot_wins", 0) or 0) + 1
        return True
    if kind == "puzzle" and ev["win"]:
        before = int(stats.get("puzzle_wins", 0) or 0)
        if "puzzle_old" not in stats:  # mark who already had the old amount of wins, so they keep the frame
            stats["puzzle_old"] = before >= FRAME_PUZZLE_OLD
        stats["puzzle_wins"] = before + 1
        return True
    if kind == "scout":
        stats["scouts_done"] = int(stats.get("scouts_done", 0) or 0) + 1
        if ev.get("gold"):
            stats["scouts_gold"] = int(stats.get("scouts_gold", 0) or 0) + 1
        if ev.get("success"):
            stats["scout_wins"] = int(stats.get("scout_wins", 0) or 0) + 1
        return True
    if kind == "find":
        stats["finds_clubs"] = int(stats.get("finds_clubs", 0) or 0) + int(ev.get("found", 1) or 1)
        return True
    if kind == "redcard":
        stats["rc_cashouts"] = int(stats.get("rc_cashouts", 0) or 0) + 1
        if ev.get("extreme"):
            stats["rc_extreme_cashouts"] = int(stats.get("rc_extreme_cashouts", 0) or 0) + 1
        return True
    if kind == "quickmatch":
        stats["qm_played"] = int(stats.get("qm_played", 0) or 0) + 1
        field = {"win": "qm_wins", "draw": "qm_draws", "loss": "qm_losses"}.get(ev.get("result"))
        if field:
            stats[field] = int(stats.get(field, 0) or 0) + 1
        return True
    if kind == "odyssey_done":
        stats["odysseys"] = int(stats.get("odysseys", 0) or 0) + 1
        if ev.get("flawless"):
            stats["odyssey_flawless"] = int(stats.get("odyssey_flawless", 0) or 0) + 1
        return True
    if kind == "round" and ev["size"] == 3 and ev["caught"] == 3 and not stats.get("hattrick"):
        stats["hattrick"] = True
        return True
    streak = ev.get("streak")
    if kind == "daily" and isinstance(streak, int) and streak > int(stats.get("best_streak", 0) or 0):
        stats["best_streak"] = streak
        return True
    return False


TRACKED_FRAMES = (
    "shiny", "legacy", "prismatic", "cosmic", "eclipse", "supernova", "questmaster", "hotstreak", "pitch", "midnight",
    "rosegold", "hattrick", "collector_silver", "collector_gold", "puzzlemaster", "stainedglass", "goldengloves", "cloud", "tidebound", "champion",
)  # frames that get a "frame unlocked" pop-up
OWNERSHIP_EVENTS = {"catch", "buy_pack", "daily_pack", "weekly_pack", "rankup", "puzzle", "pack_open", "spotlight", "pass_claim", "xp", "auction_won", "find", "market_buy"}  # events after which you may own new clubs
POPUP_TIER_COLOR = {"easy": GREEN, "medium": ORANGE, "hard": RED}


async def newly_unlocked_frames(player: Player, stats: dict, ev: dict, notify: bool) -> list[str]:
    """Frames the player has unlocked since the last check. The first check only records what is already unlocked (no pop-ups).

    Without a live interaction to answer (notify is False) nothing is marked as seen, so it is announced at the next chance.
    """
    seen = stats.get("frames_seen")
    first = not isinstance(seen, list)
    seen_set = set() if first else set(seen)
    if not first and not notify:
        return []
    unlocked = []
    for key in TRACKED_FRAMES:
        if key in seen_set:
            continue
        ownership = key in FRAME_UNLOCKS or key in ("rosegold", "collector_silver", "collector_gold")
        if ownership and not first and ev["kind"] not in OWNERSHIP_EVENTS:
            continue
        try:
            reason = await frame_lock_reason(player, key)
        except Exception:
            log.exception("Could not check frame %s", key)
            continue
        if reason is None:
            unlocked.append(key)
    if first or unlocked:
        stats["frames_seen"] = sorted(seen_set | set(unlocked))
    return [] if first else unlocked


def build_frame_preview(data: bytes | None, frame: str, theme: dict) -> bytes:
    """A small picture of one club wearing a frame (for the 'frame unlocked' pop-up)."""
    size, pad = 340, 80
    canvas = Image.new("RGB", (size + 2 * pad, size + 2 * pad), theme["bg"])
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle([pad, pad, pad + size, pad + size], radius=28, fill=theme["slot"])
    if data:
        try:
            tile = make_tile(data, (size, size), "normal", "normal")
            canvas.paste(tile, (pad, pad), tile)
        except Exception:
            log.exception("Could not draw the frame preview")
    draw_frame(canvas, (pad, pad, pad + size, pad + size), frame, 28)
    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


def frame_name(key: str) -> str:
    return FRAMES[key].split(" (")[0]


def quest_popup_embeds(finished: list, done: int, total: int, quest_master: bool) -> list[discord.Embed]:
    """The private 'quest complete' embeds. `finished` are the quests that were just completed."""
    embeds = []
    for q in finished:
        embed = discord.Embed(
            title=f"{QUEST_TIER_EMOJI.get(q['tier'], '🎯')} Quest complete!",
            description=f"**{quest_title(q)}**",
            color=POPUP_TIER_COLOR.get(q["tier"], GREEN),
        )
        embed.add_field(
            name=f"{q['tier'].title()} reward",
            value=f"**{coins_text(QUEST_REWARDS.get(q['tier'], 0))}**\nPress **Claim rewards** in /{QUESTS_GROUP} weekly",
            inline=False,
        )
        embed.set_footer(text=f"{done} of {total} quests finished this week")
        embeds.append(embed)
    if finished and total and done >= total:
        embed = discord.Embed(
            title="👑 All quests complete!",
            description="You finished **every** quest this week. Amazing work!",
            color=GOLD,
        )
        embed.add_field(name="Bonus reward", value=f"**{bonus_text(QUEST_BONUS, QUEST_BONUS_ITEMS)}** when you claim everything", inline=False)
        if not quest_master:
            embed.add_field(name="Quest Master frame", value="Claim them all to unlock it!", inline=False)
        embed.set_footer(text=f"{done} of {total} quests finished this week")
        embeds.append(embed)
    return embeds


def daily_popup_embeds(finished: list, done: int, total: int) -> list[discord.Embed]:
    """The private 'daily quest complete' embeds."""
    embeds = []
    for q in finished:
        embed = discord.Embed(
            title=f"{QUEST_TIER_EMOJI.get(q['tier'], '🎯')} Daily quest complete!",
            description=f"**{quest_title(q)}**",
            color=POPUP_TIER_COLOR.get(q["tier"], GREEN),
        )
        embed.add_field(
            name=f"{q['tier'].title()} reward",
            value=f"**{coins_text(QUEST_REWARDS.get(q['tier'], 0))}**\nPress **Claim rewards** in /{QUESTS_GROUP} daily",
            inline=False,
        )
        embed.set_footer(text=f"{done} of {total} daily quests finished today")
        embeds.append(embed)
    if finished and total and done >= total:
        embed = discord.Embed(
            title="👑 All daily quests complete!",
            description="You finished **every** daily quest today. Nice one!",
            color=GOLD,
        )
        embed.add_field(name="Bonus reward", value=f"**{bonus_text(DAILY_QUEST_BONUS, DAILY_QUEST_BONUS_ITEMS)}** when you claim everything", inline=False)
        embeds.append(embed)
    return embeds


async def send_popups(interaction: discord.Interaction, player_data, quests: list, frames: list, done: int, total: int, quest_master: bool, pass_note=None, daily=None):
    """Send the private congratulation embeds. Never raises: a missing pop-up must not break a game."""
    try:
        embeds = quest_popup_embeds(quests, done, total, quest_master)
        if daily:
            embeds += daily_popup_embeds(*daily)
        if pass_note:
            name, reached, count = pass_note
            embeds.insert(0, discord.Embed(
                title="🎟️ Club pass tier cleared!",
                description=(f"You finished the whole **{name}** pass!" if reached >= count else f"You reached **tier {reached}** of **{name}**!")
                + f"\nOpen /{CLUB_GROUP} pass to claim your reward.",
                color=GOLD,
            ))
        files = []
        if frames:
            data = None
            try:
                club = await Club.objects.filter(enabled=True, is_secret=False).order_by("?").afirst()
                if club is not None:
                    data = await asyncio.to_thread(read_image, club)
            except Exception:
                log.exception("Could not pick a club for the frame preview")
            theme = get_theme(player_data)
            for key in frames:
                embed = discord.Embed(
                    title="🖼️ Frame unlocked!",
                    description=f"You unlocked the **{frame_name(key)}** frame!\nWear it with /{CLUB_GROUP} frame.",
                    color=GOLD,
                )
                try:
                    image = await asyncio.to_thread(build_frame_preview, data, key, theme)
                    filename = f"frame_{key}.png"
                    embed.set_image(url=f"attachment://{filename}")
                    files.append(discord.File(io.BytesIO(image), filename=filename))
                except Exception:
                    log.exception("Could not draw a frame preview")
                embeds.append(embed)
        if not embeds:
            return
        embeds = embeds[:10]
        if interaction.response.is_done():
            await interaction.followup.send(embeds=embeds, files=files, ephemeral=True)
        else:
            await interaction.response.send_message(embeds=embeds, files=files, ephemeral=True)
    except Exception:
        log.exception("Could not send a congratulation pop-up")


def get_fragments(extra_data) -> dict[int, list[int]]:
    """{logo id: sorted fragment numbers (0 to 15) the player owns}."""
    raw = (extra_data or {}).get(FRAGMENT_KEY)
    owned: dict[int, list[int]] = {}
    if isinstance(raw, dict):
        for key, value in raw.items():
            try:
                logo_id = int(key)
            except (TypeError, ValueError):
                continue
            if isinstance(value, list):
                owned[logo_id] = sorted({n for n in value if isinstance(n, int) and 0 <= n < FRAGMENT_COUNT})
    return owned


async def load_logos() -> list:
    """Every league logo that has a picture, in the order they were added."""
    return [logo async for logo in LeagueLogo.objects.select_related("family").order_by("id") if logo.image]


def logo_title(logo) -> str:
    name = (logo.name or "").strip()
    if name:
        return name
    family = getattr(logo, "family", None)
    return f"{family.name} logo" if family is not None else f"{NO_FAMILY_TITLE} logo"


def read_logo_image(logo) -> bytes:
    with logo.image.open("rb") as f:
        return f.read()


def fragment_event(ev: dict) -> bool:
    """Does this event get a chance (FRAGMENT_CHANCE) to drop a fragment? Only wins and claims count, never button presses."""
    kind = ev["kind"]
    if kind in ("catch", "daily", "daily_pack", "weekly_pack", "claim"):
        return True
    if kind == "puzzle":
        return bool(ev.get("win"))
    if kind == "scout":  # one chance per mission that worked (every mode alike)
        return bool(ev.get("success"))
    if kind == "penalty":
        mode = ev.get("mode")
        if mode == "endless":  # a run counts as a win once it is long enough to earn the prize pack
            return int(ev.get("streak", 0) or 0) >= PENALTY_ENDLESS_PACK_STREAK
        return mode in ("bot", "friend", "keeper") and bool(ev.get("win"))  # freeplay never counts
    return False


async def grant_fragment(player: Player, stats: dict, rng=random, only_logo=None) -> dict | None:
    """Give the player one random fragment they don't have yet (of one logo if `only_logo` is given). The caller holds the user lock and saves the player.

    `stats` (the player's progress numbers) is changed in place when a logo is finished. Coins for a finished logo are
    NOT paid here: the caller pays result["coins"] after saving. Returns None if there is nothing left to give.
    """
    logos = await load_logos()
    owned = get_fragments(player.extra_data)
    pool = [(logo, n) for logo in logos for n in range(FRAGMENT_COUNT) if n not in owned.get(logo.id, []) and (only_logo is None or logo.id == only_logo.id)]
    if not pool:
        return None
    logo, number = rng.choice(pool)
    have = sorted(owned.get(logo.id, []) + [number])
    owned[logo.id] = have
    data = dict(player.extra_data or {})
    data[FRAGMENT_KEY] = {str(logo_id): numbers for logo_id, numbers in owned.items()}
    complete = len(have) >= FRAGMENT_COUNT
    packs = 0
    if complete:
        done = stats.get("logos_complete")
        done = list(done) if isinstance(done, list) else []
        if logo.id not in done:
            done.append(logo.id)
        stats["logos_complete"] = sorted(done)
        packs = FRAGMENT_COMPLETE_PACKS
        inventory = get_inventory(data)
        inventory["prismatic_pack"] = inventory.get("prismatic_pack", 0) + packs
        inventory["attack_chest_ultra"] = inventory.get("attack_chest_ultra", 0) + FRAGMENT_COMPLETE_CHESTS
        data[INVENTORY_KEY] = inventory
    player.extra_data = data
    return {
        "logo": logo,
        "number": number,
        "have": have,
        "complete": complete,
        "coins": FRAGMENT_COMPLETE_COINS if complete else 0,
        "packs": packs,
        "chests": FRAGMENT_COMPLETE_CHESTS if complete else 0,
    }


def fragment_shop_left(extra_data) -> int:
    """How many League fragments the player can still buy this week."""
    raw = (extra_data or {}).get(FRAGMENT_SHOP_KEY)
    week, _reset = quest_week()
    bought = int(raw.get("bought", 0) or 0) if isinstance(raw, dict) and raw.get("week") == week else 0
    return max(0, fragment_limit() - bought)


def fragment_summary(extra_data, logos: list) -> str:
    """One line for /club collection: fragments found and logos finished."""
    if not logos:
        return ""
    owned = get_fragments(extra_data)
    found = sum(len(owned.get(logo.id, [])) for logo in logos)
    finished = sum(1 for logo in logos if len(owned.get(logo.id, [])) >= FRAGMENT_COUNT)
    return f"🧩 **{found}/{FRAGMENT_COUNT * len(logos)}** logo fragments • **{finished}/{len(logos)}** logos finished"


def fragment_line(logo, have) -> str:
    done = len(have) >= FRAGMENT_COUNT
    return f"🧩 {logo_title(logo)}: {len(have)}/{FRAGMENT_COUNT}" + (" ✅" if done else "")


def message_channel(message):
    return getattr(message, "channel", None) if message is not None else None


def fragment_reward_text(result: dict) -> str:
    """What finishing a league logo gives, e.g. '1 prismatic pack, 1 Ultra Attack Chest and 10,000 coins'."""
    parts = []
    if result.get("packs"):
        parts.append(f"**{result['packs']} prismatic pack{'s' if result['packs'] != 1 else ''}** 🌈")
    if result.get("chests"):
        parts.append(f"**{result['chests']} Ultra Attack Chest{'s' if result['chests'] != 1 else ''}** 🔱")
    if result.get("coins") and settings.currency_name:
        parts.append(f"**{coins_text(result['coins'])}**")
    if len(parts) > 1:
        return ", ".join(parts[:-1]) + " and " + parts[-1]
    return parts[0] if parts else "a completed logo"


async def send_logo_reward_message(result: dict, interaction: discord.Interaction):
    """The private message a player gets when they finish a league logo. Never raises."""
    try:
        embed = discord.Embed(
            title="🏆 You finished a league logo!",
            description=(
                f"You collected all {FRAGMENT_COUNT} fragments of **{logo_title(result['logo'])}**.\n"
                f"Your reward: {fragment_reward_text(result)}."
            ),
            color=GOLD,
        )
        if result.get("packs"):
            embed.set_footer(text=f"Open your packs and chests in /{CLUB_GROUP} inventory")
        await interaction.followup.send(embed=embed, ephemeral=True)
    except Exception:
        log.exception("Could not send the logo reward message")


async def announce_fragment(result: dict, user_id: int, interaction: discord.Interaction | None = None, channel=None):
    """Tell everyone: the player found a fragment. Public, never raises."""
    try:
        logo = result["logo"]
        have = result["have"]
        name = logo_title(logo)
        if result["complete"]:
            embed = discord.Embed(
                title="🏆 Logo complete!",
                description=f"<@{user_id}> finished the **{name}** logo!",
                color=GOLD,
            )
            if interaction is None:  # no way to send a private message, so say what they got here
                embed.description += f"\nThey earned {fragment_reward_text(result)}."
        else:
            embed = discord.Embed(
                title="🧩 New fragment unlocked!",
                description=f"<@{user_id}> unlocked a new **{name}** fragment!",
                color=GREEN,
            )
        embed.add_field(name="Logo progress", value=f"{len(have)}/{FRAGMENT_COUNT} fragments", inline=False)
        embed.set_footer(text=f"See it in /{CLUB_GROUP} gallery")
        kwargs = {"embed": embed, "allowed_mentions": discord.AllowedMentions.none()}
        try:
            data = await asyncio.to_thread(read_logo_image, logo)
            image = await asyncio.to_thread(render_fragments, data, have, PUZZLE_SIZE, PUZZLE_SIZE)
            embed.set_image(url="attachment://fragments.png")
            kwargs["file"] = discord.File(io.BytesIO(image), filename="fragments.png")
        except Exception:
            log.exception("Could not draw the fragment picture")
        if interaction is not None:
            try:
                if interaction.response.is_done():
                    await interaction.followup.send(**kwargs)
                else:
                    await interaction.response.send_message(**kwargs)
                if result["complete"]:
                    await send_logo_reward_message(result, interaction)
                return
            except Exception:
                log.exception("Could not answer with the fragment message")
                channel = channel or getattr(interaction, "channel", None)
                if "file" in kwargs:
                    kwargs["file"] = discord.File(io.BytesIO(image), filename="fragments.png")
        if channel is not None:
            await channel.send(**kwargs)
    except Exception:
        log.exception("Could not announce a fragment")


async def fire_quest(user_id: int, ev: dict, interaction: discord.Interaction | None = None, channel=None):
    """Tell the quest system that something happened. Never raises, so it can't break a game.

    With an interaction, the player also gets a private pop-up for each quest they just finished and each frame they just unlocked.
    """
    popup = None
    found = None
    level_up = None  # (levels reached, clubs counted) for the private level-up embed
    try:
        async with user_lock(user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=user_id)
            state, created = await current_quests(player)
            was_done = [q["progress"] >= q["target"] for q in state["quests"]]
            changed = apply_quest_event(state, ev) or created
            daily_state, daily_created = await current_daily(player)
            daily_was = [q["progress"] >= q["target"] for q in daily_state["quests"]]
            if apply_quest_event(daily_state, ev) or daily_created:
                player.extra_data = {**(player.extra_data or {}), DAILY_QUESTS_KEY: daily_state}
                changed = True
            raw = (player.extra_data or {}).get(QSTATS_KEY)
            stats = dict(raw) if isinstance(raw, dict) else {}
            before = repr(stats)
            update_stats(stats, ev)
            pass_note = None
            xp = ev.get("xp")
            if isinstance(xp, int) and xp > 0:
                try:
                    gained, cleared, pass_note = await add_pass_xp(player, xp)
                except Exception:
                    log.exception("Could not add club pass XP")
                    gained, cleared = False, 0
                if gained:
                    changed = True
                if cleared:
                    apply_quest_event(state, {"kind": "pass_tier", "n": cleared})
            if fragment_event(ev) and random.random() < FRAGMENT_CHANCE:
                try:
                    found = await grant_fragment(player, stats)
                except Exception:
                    log.exception("Could not give a fragment")
                if found is not None:
                    changed = True
                    apply_quest_event(state, {"kind": "fragment"})
            level_coins = 0
            if ev.get("kind") == "catch":  # Player Levels: every club caught from a spawn or /guess counts
                before_data = player.extra_data
                try:
                    lv = load_sibling("levels")
                    reached = lv.count_catch(player)
                    changed = True
                    if reached:
                        level_coins = lv.pay(reached)
                        level_up = (reached, lv.catches_of(player.extra_data))
                except Exception:
                    log.exception("Could not count a catch for Player Levels")
                    player.extra_data = before_data
            player.extra_data = {**(player.extra_data or {}), QSTATS_KEY: stats}  # so the frame checks see the new numbers
            frames = []
            try:
                frames = await newly_unlocked_frames(player, stats, ev, interaction is not None)
            except Exception:
                log.exception("Could not check for new frames")
            if repr(stats) != before:
                changed = True
            if changed:
                await save_quests(player, state)
            if found is not None and found["coins"] and settings.currency_name:
                await player.add_money(found["coins"])
            if level_coins and settings.currency_name:
                await player.add_money(level_coins)
            finished = [q for index, q in enumerate(state["quests"]) if q["progress"] >= q["target"] and not was_done[index]]
            daily_finished = [q for index, q in enumerate(daily_state["quests"]) if q["progress"] >= q["target"] and not daily_was[index]]
            if interaction is not None and (finished or frames or pass_note or daily_finished):
                done = sum(1 for q in state["quests"] if q["progress"] >= q["target"])
                daily_done = sum(1 for q in daily_state["quests"] if q["progress"] >= q["target"])
                daily_info = (daily_finished, daily_done, len(daily_state["quests"])) if daily_finished else None
                popup = (dict(player.extra_data or {}), finished, frames, done, len(state["quests"]), bool(stats.get("quest_master")), pass_note, daily_info)
    except Exception:
        log.exception("Could not update quest progress")
    if level_up is not None:
        try:
            await load_sibling("levels").send_levelup(interaction, *level_up)
        except Exception:
            log.exception("Could not send the level-up embed")
    if popup is not None:
        await send_popups(interaction, *popup)
    if found is not None:
        await announce_fragment(found, user_id, interaction, channel)
    if ev.get("kind") != "bingo":  # tiles ticked / rows finished since the last event count for the bingo quests (their own events, so no loop)
        try:
            for bingo_ev in load_sibling("bingo").pop_quest_events(user_id):
                await fire_quest(user_id, bingo_ev, interaction, channel)
        except Exception:
            log.exception("Could not count the bingo quests")
    if interaction is not None:  # a row, column or full bingo card finished since the player last heard
        try:
            await load_sibling("bingo").send_notices(user_id, interaction)
        except Exception:
            log.exception("Could not send the bingo notices")


def quest_title(q: dict) -> str:
    spec = QUEST_POOL.get(q["id"])
    if spec is None:
        return "Retired quest"
    family = spec.get("family", "")
    family = "other clubs" if family == "Other" else family
    return spec["title"].format(target=q["target"], family=family, seconds=spec.get("seconds", ""))


def quest_bar(progress: int, target: int, length: int = 10) -> str:
    filled = min(length, int(length * progress / target)) if target else length
    return "▰" * filled + "▱" * (length - filled)


def get_inventory(extra_data) -> dict:
    raw = (extra_data or {}).get(INVENTORY_KEY)
    if not isinstance(raw, dict):
        return {}
    return {key: value for key, value in raw.items() if isinstance(value, int) and value > 0}


def inventory_line(extra_data) -> str:
    inventory = get_inventory(extra_data)
    parts = [
        (
            f"{SHOP_ITEMS[key]['emoji']} {SHOP_ITEMS[key]['name']}"
            if SHOP_ITEMS[key].get("once")
            else f"{SHOP_ITEMS[key]['emoji']} {inventory[key]} {SHOP_ITEMS[key]['name'].lower()}{'s' if inventory[key] != 1 else ''}"
        )
        for key in SHOP_ITEMS
        if inventory.get(key)
    ]
    return "🎒 Inventory: " + ", ".join(parts) if parts else ""


def items_text(items) -> str:
    """'1x 💎 Shiny Pack and 1x ⭐ Legacy Pack'."""
    parts = [f"{amount}x {SHOP_ITEMS[key]['emoji']} {SHOP_ITEMS[key]['name']}" for key, amount in items]
    return " and ".join(parts)


def bonus_text(coins: int, items) -> str:
    """'2,500 coins + 1x 🌈 Prismatic Pack'."""
    return " + ".join([coins_text(coins)] + [f"{amount}x {SHOP_ITEMS[key]['emoji']} {SHOP_ITEMS[key]['name']}" for key, amount in items])


def add_items_in_memory(player: Player, items):
    """Put stored items into a player's inventory without saving (the caller saves right after, inside the same lock)."""
    data = dict(player.extra_data or {})
    inventory = get_inventory(data)
    for key, amount in items:
        inventory[key] = inventory.get(key, 0) + amount
    data[INVENTORY_KEY] = inventory
    player.extra_data = data


async def claim_quests(user_id: int):
    """Claim the finished quests. Returns (message, frame keys unlocked just now, extra data for drawing the pop-up)."""
    unlocked: list[str] = []
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        state, created = await current_quests(player)
        total = 0
        done = 0
        for q in state["quests"]:
            if q["progress"] >= q["target"] and not q["claimed"]:
                q["claimed"] = True
                total += QUEST_REWARDS.get(q["tier"], 0)
                done += 1
        bonus = False
        if state["quests"] and all(q["claimed"] for q in state["quests"]) and not state.get("bonus"):
            state["bonus"] = True
            total += QUEST_BONUS
            bonus = True
        if not done and not bonus:
            if created:
                await save_quests(player, state)
            return "You have no finished quests to claim yet.", [], None
        first_clear = False
        if bonus:
            add_items_in_memory(player, QUEST_BONUS_ITEMS)  # saved together with the quests just below
            raw = (player.extra_data or {}).get(QSTATS_KEY)
            stats = dict(raw) if isinstance(raw, dict) else {}
            if not stats.get("quest_master"):
                stats["quest_master"] = True
                first_clear = True
                unlocked.append("questmaster")
                if isinstance(stats.get("frames_seen"), list) and "questmaster" not in stats["frames_seen"]:
                    stats["frames_seen"] = sorted(stats["frames_seen"] + ["questmaster"])
                data = dict(player.extra_data or {})
                data[QSTATS_KEY] = stats
                player.extra_data = data
        await save_quests(player, state)
        if settings.currency_name and total:
            await player.add_money(total)
    text = f"You claimed {coins_text(total)} for {done} finished quest{'s' if done != 1 else ''}!"
    if bonus:
        text += f"\n🎉 That includes the {coins_text(QUEST_BONUS)} bonus for finishing all of this week's quests!"
        text += f"\n🎁 You also got {items_text(QUEST_BONUS_ITEMS)} - they're in your inventory (/{CLUB_GROUP} inventory)."
    if first_clear:
        text += f"\n🖼️ You unlocked the **Quest Master** frame! Wear it with /{CLUB_GROUP} frame."
    return text, unlocked, dict(player.extra_data or {})


async def claim_daily_quests(user_id: int) -> str:
    """Claim the finished daily quests (and the bonus once all of them are claimed). Returns the message to show."""
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        state, created = await current_daily(player)
        total = 0
        done = 0
        for q in state["quests"]:
            if q["progress"] >= q["target"] and not q["claimed"]:
                q["claimed"] = True
                total += QUEST_REWARDS.get(q["tier"], 0)
                done += 1
        bonus = False
        if state["quests"] and all(q["claimed"] for q in state["quests"]) and not state.get("bonus"):
            state["bonus"] = True
            total += DAILY_QUEST_BONUS
            bonus = True
        if not done and not bonus:
            if created:
                await save_daily(player, state)
            return "You have no finished daily quests to claim yet."
        if bonus:
            add_items_in_memory(player, DAILY_QUEST_BONUS_ITEMS)
        await save_daily(player, state)
        if settings.currency_name and total:
            await player.add_money(total)
    text = f"You claimed {coins_text(total)} for {done} finished daily quest{'s' if done != 1 else ''}!"
    if bonus:
        text += f"\n🎉 That includes the {coins_text(DAILY_QUEST_BONUS)} bonus for finishing all of today's quests!"
        text += f"\n🎁 You also got {items_text(DAILY_QUEST_BONUS_ITEMS)} - it's in your inventory (/{CLUB_GROUP} inventory)."
    return text


async def reroll_quest(user_id: int, index: int) -> str:
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        state, _created = await current_quests(player)
        quests = state["quests"]
        if not 0 <= index < len(quests):
            return "I couldn't find that quest."
        q = quests[index]
        if q["progress"] >= q["target"] or q["claimed"]:
            return "That quest is already finished, so it can't be rerolled."
        if state.get("rerolls", 0) >= reroll_limit():
            return f"You've already used {reroll_limit()} rerolls this week."
        inventory = get_inventory(player.extra_data)
        if not inventory.get("quest_reroll"):
            return f"You don't have a reroll token. Buy one in /{CLUB_GROUP} shop."

        allowed = await quest_eligibility(player)
        others = [item for position, item in enumerate(quests) if position != index]
        used_groups = {QUEST_POOL[item["id"]]["group"] for item in others if item["id"] in QUEST_POOL}
        has_luck = any(QUEST_POOL[item["id"]]["luck"] for item in others if item["id"] in QUEST_POOL)
        taken_ids = {item["id"] for item in quests}
        options = sorted(
            qid
            for qid in allowed
            if QUEST_POOL[qid]["tier"] == q["tier"]
            and qid not in taken_ids
            and QUEST_POOL[qid]["group"] not in used_groups
            and not (QUEST_POOL[qid]["luck"] and has_luck)
        )
        if not options:
            return "There's no other quest of that level to swap in right now."
        rng = random.Random(f"{player.discord_id}:{state['week']}:{state.get('rerolls', 0)}:{index}")
        quests[index] = make_quest_entry(rng.choice(options))
        state["rerolls"] = state.get("rerolls", 0) + 1

        inventory["quest_reroll"] -= 1
        data = dict(player.extra_data or {})
        data[INVENTORY_KEY] = inventory
        data[QUESTS_KEY] = state
        player.extra_data = data
        await player.asave(update_fields=["extra_data"])
    return f"🔄 Rerolled! Your new quest: **{quest_title(quests[index])}**"


def penalty_event(
    mode: str, results, win: bool, dirs, panenkas: int, completed: bool, streak: int = 0, long: bool = False
) -> dict:
    results = list(results)
    return {
        "kind": "penalty",
        "mode": mode,
        "long": long,
        "win": bool(win),
        "completed": completed,
        "perfect": len(results) >= PENALTY_KICKS and all(results[:PENALTY_KICKS]),
        "perfect_long": long and len(results) >= PENALTY_LONG_KICKS and all(results),
        "first_missed": bool(results) and not results[0],
        "dirs": sorted(dirs),
        "panenkas": panenkas,
        "streak": streak,
        "goals": streak if mode == "endless" else sum(1 for result in results if result),
        "day": uk_today(),
    }


def keeper_event(saved, fingertips: int, win: bool, completed: bool) -> dict:
    """The quest event for a /penalty goalkeeper game. `saved` has one True/False for every shot you faced."""
    saves = sum(1 for result in saved if result)
    event = penalty_event("keeper", [], win, [], 0, completed)
    event.update(
        saves=saves,
        fingertips=fingertips,
        clean=bool(saved) and len(saved) >= KEEPER_SHOTS and saves == len(saved),
    )
    return event


# ---------------------------------------------------------------------------
# Club pass
# ---------------------------------------------------------------------------

PASS_BASE = 280  # size of a reward picture before it is shrunk into the pass picture
PASS_MARGIN = 58  # room round it for the frame
PASS_BIG, PASS_MID = 360, 240  # outer sizes of the next-tier picture and of the smaller ones
PASS_LIST_PER_PAGE = 10


async def active_pass():
    """The one live pass (switched on in the admin panel and not past its end date), or None."""
    async for club_pass in ClubPass.objects.filter(enabled=True).order_by("id"):
        if club_pass.is_live():
            return club_pass
    return None


async def pass_tiers(club_pass) -> list:
    """The tiers of a pass in order. A tier's number is its place in this list (1 is the first)."""
    return [
        tier
        async for tier in ClubPassTier.objects.filter(club_pass_id=club_pass.id)
        .select_related("club", "fragment_logo")
        .order_by("position", "id")
    ]


def get_pass_data(extra_data) -> dict:
    raw = (extra_data or {}).get(PASS_KEY)
    xp: dict[str, int] = {}
    claimed: dict[str, list[int]] = {}
    if isinstance(raw, dict):
        if isinstance(raw.get("xp"), dict):
            xp = {str(key): int(value) for key, value in raw["xp"].items() if isinstance(value, int) and value > 0}
        if isinstance(raw.get("claimed"), dict):
            claimed = {str(key): [i for i in value if isinstance(i, int)] for key, value in raw["claimed"].items() if isinstance(value, list)}
    return {"xp": xp, "claimed": claimed}


def put_pass_data(player, data: dict):
    extra = dict(player.extra_data or {})
    extra[PASS_KEY] = data
    player.extra_data = extra


def pass_progress(club_pass, tiers: list, data: dict) -> dict:
    per = max(1, int(club_pass.xp_per_tier or 1))
    total = len(tiers)
    cap = total * per
    xp = min(cap, int(data["xp"].get(str(club_pass.id), 0) or 0))
    reached = min(total, xp // per)
    claimed = set(data["claimed"].get(str(club_pass.id), []))
    ready = [index for index, tier in enumerate(tiers, 1) if index <= reached and tier.id not in claimed]
    return {"xp": xp, "per": per, "total": total, "cap": cap, "reached": reached, "claimed": claimed, "ready": ready}


def xp_boost_end(extra_data):
    """When the player's XP Boost ends, or None if no boost is running."""
    raw = (extra_data or {}).get(XP_BOOST_KEY)
    try:
        end = datetime.fromisoformat(raw)
    except (TypeError, ValueError):
        return None
    if end.tzinfo is None:
        end = end.replace(tzinfo=dt_timezone.utc)
    return end if end > timezone.now() else None


async def add_pass_xp(player: Player, xp: int):
    """Add club pass XP to the live pass. The caller holds the user lock and saves the player.

    Returns (changed, tiers cleared by this XP, (pass name, tier now reached, tier count) or None).
    """
    club_pass = await active_pass()
    if club_pass is None or xp <= 0:
        return False, 0, None
    total = await ClubPassTier.objects.filter(club_pass_id=club_pass.id).acount()
    if not total:
        return False, 0, None
    if xp_boost_end(player.extra_data) is not None:
        xp *= XP_BOOST_FACTOR
    data = get_pass_data(player.extra_data)
    per = max(1, int(club_pass.xp_per_tier or 1))
    key = str(club_pass.id)
    before = int(data["xp"].get(key, 0) or 0)
    after = min(total * per, before + xp)
    if after == before:
        return False, 0, None
    data["xp"][key] = after
    put_pass_data(player, data)
    cleared = after // per - before // per
    return True, cleared, ((club_pass.name, after // per, total) if cleared else None)


def reward_emoji(tier) -> str:
    if (tier.emoji or "").strip():
        return tier.emoji.strip()
    kind = tier.reward_type
    if kind == "coins":
        return "🪙"
    if kind == "item":
        return SHOP_ITEMS.get(tier.item, {}).get("emoji", "🎁")
    if kind == "fragment":
        return "🧩"
    if kind == "frame":
        return "🖼️"
    return TIER_EMOJI.get(tier.club_variant, "⚽")


def reward_name(tier) -> str:
    kind = tier.reward_type
    if kind == "club":
        name = tier.club.name if tier.club is not None else "a club"
        variant = tier.club_variant
        text = f"{name} ({TIER_NAME[variant]})" if variant in TIER_NAME else name
        quantity = max(1, int(tier.club_quantity or 1))
        return f"{text} x{quantity}" if quantity > 1 else text
    if kind == "coins":
        return f"{tier.coins} {settings.currency_name or 'coins'}"
    if kind == "item":
        item = SHOP_ITEMS.get(tier.item)
        quantity = int(tier.item_quantity or 1)
        return (item["name"] if item else str(tier.item)) + (f" x{quantity}" if quantity > 1 else "")
    if kind == "fragment":
        title = logo_title(tier.fragment_logo) if tier.fragment_logo is not None else "League logo"
        return f"{title} fragment #{tier.fragment_piece}"
    if kind == "frame":
        return f"{frame_name(tier.frame)} frame" if tier.frame in FRAMES else "Frame"
    return "Reward"


def reward_text(tier) -> str:
    return f"{reward_emoji(tier)} {reward_name(tier)}"


async def reward_data(tier) -> bytes | None:
    """The picture for a reward: the club's logo for a club, otherwise the picture uploaded in the admin panel."""
    try:
        if tier.reward_type == "club":
            if tier.club is not None:
                return await asyncio.to_thread(read_image, tier.club)
            return None
        if tier.image:
            return await asyncio.to_thread(read_logo_image, tier)
    except Exception:
        log.exception("Could not read the picture of a pass reward")
    return None


def draw_reward_icon(canvas, box, tier, theme):
    """A simple built-in picture for a reward that has no uploaded image (coins, items and fragments)."""
    x0, y0, x1, y1 = box
    size = x1 - x0
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    pen = ImageDraw.Draw(canvas)
    kind = tier.reward_type
    text, font = "", get_font(int(size * 0.17))
    if kind == "coins":
        r = size * 0.25
        cy -= size * 0.06
        pen.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(235, 180, 40), outline=(140, 96, 14), width=5)
        pen.ellipse([cx - r * 0.72, cy - r * 0.72, cx + r * 0.72, cy + r * 0.72], outline=(255, 232, 140), width=4)
        draw_star(pen, cx, cy, r * 0.42, (255, 240, 170))
        text = str(tier.coins)
    elif kind == "fragment":
        side = size * 0.36
        left, top = cx - side / 2, cy - side / 2 - size * 0.04
        accent = theme["accent"]
        pen.rectangle([left, top, left + side, top + side], fill=accent)
        pen.ellipse([left + side - side * 0.16, top + side * 0.3, left + side + side * 0.16, top + side * 0.62], fill=accent)
        pen.ellipse([left + side * 0.3, top - side * 0.16, left + side * 0.62, top + side * 0.16], fill=theme["slot"])
        pen.ellipse([left - side * 0.16, top + side * 0.3, left + side * 0.16, top + side * 0.62], fill=theme["slot"])
        pen.ellipse([left + side * 0.3, top + side - side * 0.16, left + side * 0.62, top + side + side * 0.16], fill=accent)
        text = f"#{tier.fragment_piece}"
    elif kind == "item":
        colour = {
            "club_pack": (70, 120, 220), "legacy_pack": (214, 160, 40), "shiny_pack": (90, 190, 240), "prismatic_pack": (170, 90, 220), "cosmic_pack": (60, 40, 150), "blood_chest": (160, 20, 34),
            "quest_reroll": (60, 170, 110), "streak_revive": (230, 100, 30), "penalty_pass": (200, 50, 70), "spotlight_token": (226, 150, 30),
            "lottery_ticket": (60, 150, 200), "gold_ticket": (214, 160, 30), "attack_chest": (150, 70, 200), "shard_box": (40, 170, 180),
        }.get(tier.item, theme["accent"])
        w, h = size * 0.42, size * 0.54
        left, top = cx - w / 2, cy - h / 2 - size * 0.05
        pen.rounded_rectangle([left, top, left + w, top + h], radius=18, fill=colour, outline=(255, 255, 255), width=4)
        mx, my = cx, top + h / 2
        if tier.item in ("club_pack", "legacy_pack", "spotlight_token", "lottery_ticket", "gold_ticket", "attack_chest", "blood_chest"):
            draw_star(pen, mx, my, w * 0.3, (255, 240, 170))
        elif tier.item in ("shiny_pack", "prismatic_pack", "shard_box"):
            draw_diamond(pen, mx, my, w * 0.3, (235, 250, 255))
        elif tier.item == "streak_revive":
            draw_flame(pen, mx, my, w * 0.3, (255, 230, 120))
        elif tier.item == "quest_reroll":
            pen.arc([mx - w * 0.24, my - w * 0.24, mx + w * 0.24, my + w * 0.24], 40, 320, fill=(255, 255, 255), width=6)
            pen.polygon([(mx + w * 0.24, my - w * 0.34), (mx + w * 0.38, my - w * 0.08), (mx + w * 0.1, my - w * 0.12)], fill=(255, 255, 255))
        else:
            pen.rectangle([mx - w * 0.3, my - h * 0.12, mx + w * 0.3, my + h * 0.12], fill=(255, 240, 170))
        quantity = int(tier.item_quantity or 1)
        text = f"x{quantity}" if quantity > 1 else ""
    if text:
        width = pen.textlength(text, font=font)
        pen.text((cx - width / 2, y1 - size * 0.27), text, font=font, fill=theme["text"])


def render_pass_square(tier, data: bytes | None, theme: dict, frame: str) -> Image.Image:
    """One reward picture wearing a frame: the player's own frame, or the frame itself when the reward is a frame."""
    size = PASS_BASE + 2 * PASS_MARGIN
    canvas = Image.new("RGB", (size, size), theme["bg"])
    box = (PASS_MARGIN, PASS_MARGIN, PASS_MARGIN + PASS_BASE, PASS_MARGIN + PASS_BASE)
    pen = ImageDraw.Draw(canvas)
    pen.rounded_rectangle(list(box), radius=28, fill=theme["slot"])
    kind = tier.reward_type
    use_frame = frame
    if kind == "club":
        if data and tier.club is not None:
            tile = make_tile(data, (PASS_BASE, PASS_BASE), club_kind(tier.club, tier.club_variant), tier.club_variant)
            canvas.paste(tile, (PASS_MARGIN, PASS_MARGIN), tile)
        else:
            pen.text((size / 2 - 20, size / 2 - 40), "?", font=get_font(100), fill=theme["line"])
    elif kind == "frame":
        use_frame = tier.frame if tier.frame in FRAMES else "none"
        label = "NEW FRAME"
        font = get_font(34)
        pen.text((size / 2 - pen.textlength(label, font=font) / 2, size / 2 - 18), label, font=font, fill=theme["line"])
    elif data:
        try:
            with Image.open(io.BytesIO(data)) as source:
                art = ImageOps.contain(source.convert("RGBA"), (int(PASS_BASE * 0.8), int(PASS_BASE * 0.8)))
            canvas.paste(art, (PASS_MARGIN + (PASS_BASE - art.width) // 2, PASS_MARGIN + (PASS_BASE - art.height) // 2), art)
        except Exception:
            log.exception("Could not draw a pass reward picture")
    else:
        draw_reward_icon(canvas, box, tier, theme)
    if use_frame and use_frame != "none":
        draw_frame(canvas, box, use_frame, 28)
    return canvas


def pass_entries(tiers: list, state: dict) -> list:
    """Which tiers to show: the first reward you haven't claimed yet big, the two after it, and the last tier of the pass.

    The big picture only moves on once you have CLAIMED its reward. If it is already unlocked it is marked "ready".
    """
    total = len(tiers)
    if not total:
        return []
    claimed = state["claimed"]
    upcoming = [(index, tier) for index, tier in enumerate(tiers, 1) if tier.id not in claimed]
    if not upcoming:
        return [(total, tiers[-1], "done")]
    first_role = "ready" if upcoming[0][0] <= state["reached"] else "big"
    entries = [(upcoming[0][0], upcoming[0][1], first_role)]
    entries += [(index, tier, "mid") for index, tier in upcoming[1:3]]
    if entries[-1][0] != total:
        entries.append((total, tiers[-1], "final"))
    return entries


def build_pass_image(entries: list, theme: dict, frame: str, per: int) -> bytes:
    """One wide picture: the next reward big, the two after it, a gap and the final reward."""
    pad, gap, divider, top, bottom = 40, 24, 56, 64, 92
    sizes = [PASS_BIG if role in ("big", "ready", "done") else PASS_MID for _i, _t, role, _d in entries]
    width = 2 * pad + sum(sizes) + gap * (len(entries) - 1) + (divider if any(role == "final" for _i, _t, role, _d in entries) else 0)
    height = top + max(sizes) + bottom
    canvas = Image.new("RGB", (width, height), theme["bg"])
    pen = ImageDraw.Draw(canvas, "RGBA")
    label_font, name_font, small_font = get_font(30), get_font(28), get_font(24)
    x = pad
    for (index, tier, role, data), outer in zip(entries, sizes):
        if role == "final":
            for k in range(3):
                pen.ellipse([x + 8 + k * 16 - 6, top + max(sizes) / 2 - 5, x + 8 + k * 16 + 4, top + max(sizes) / 2 + 5], fill=theme["line"])
            x += divider
        square = scaled_pass_square(tier, data, theme, frame, outer)
        y = top + (max(sizes) - outer) // 2
        canvas.paste(square, (x, y))
        caption = {"big": f"NEXT - TIER {index}", "ready": f"READY - TIER {index}", "done": "PASS COMPLETE", "final": f"FINAL - TIER {index}"}.get(role, f"TIER {index}")
        colour = theme["accent"] if role in ("big", "ready", "final", "done") else theme["text"]
        pen.text((x + (outer - pen.textlength(caption, font=label_font)) / 2, 16), caption, font=label_font, fill=colour)
        name = fit_text(pen, reward_name(tier), name_font, outer)
        pen.text((x + (outer - pen.textlength(name, font=name_font)) / 2, top + max(sizes) + 14), name, font=name_font, fill=theme["text"])
        need = "UNLOCKED - CLAIM IT!" if role == "ready" else f"{index * per} XP"
        pen.text((x + (outer - pen.textlength(need, font=small_font)) / 2, top + max(sizes) + 52), need, font=small_font, fill=theme["line"])
        x += outer + gap
    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


def scaled_pass_square(tier, data, theme, frame, outer: int) -> Image.Image:
    """The reward picture shrunk so the picture and its frame together fill `outer` pixels."""
    square = render_pass_square(tier, data, theme, frame)
    return square.resize((outer, outer), Image.LANCZOS)


def pass_embed(club_pass, state: dict, note: str = "", boost=None) -> discord.Embed:
    reached, total, per = state["reached"], state["total"], state["per"]
    into = state["xp"] - reached * per
    if reached >= total:
        bar = f"{quest_bar(1, 1, 12)} **Pass complete!**"
    else:
        bar = f"{quest_bar(into, per, 12)} {into}/{per} XP to tier {reached + 1}"
    lines = [f"Tier **{reached}/{total}** - **{state['xp']}/{state['cap']} XP**", bar]
    if state["ready"]:
        count = len(state["ready"])
        lines.append(f"🎁 **{count} reward{'s' if count != 1 else ''} ready to claim!**")
    if boost is not None:
        lines.append(f"⚡ **XP Boost** ends <t:{int(boost.timestamp())}:R>")
    if club_pass.ends_at is not None:
        lines.append(f"⏳ Ends <t:{int(club_pass.ends_at.timestamp())}:R>")
    if note:
        lines.append(note)
    return discord.Embed(title=f"🎟️ {club_pass.name}", description="\n".join(lines), color=GOLD)


async def pass_overview(user_id: int):
    """Everything /club pass needs to draw the live pass for one player, or None when no pass is live."""
    club_pass = await active_pass()
    if club_pass is None:
        return None
    tiers = await pass_tiers(club_pass)
    if not tiers:
        return None
    player, _ = await Player.objects.aget_or_create(discord_id=user_id)
    state = pass_progress(club_pass, tiers, get_pass_data(player.extra_data))
    frame = (player.extra_data or {}).get(FRAME_KEY, "none")
    return {
        "pass": club_pass,
        "tiers": tiers,
        "state": state,
        "theme": get_theme(player.extra_data),
        "frame": frame if frame in FRAMES else "none",
        "boost": xp_boost_end(player.extra_data),
    }


async def render_pass_menu(overview: dict, note: str = ""):
    """(embed, file) for the main /club pass screen."""
    state = overview["state"]
    entries = []
    for index, tier, role in pass_entries(overview["tiers"], state):
        entries.append((index, tier, role, await reward_data(tier)))
    embed = pass_embed(overview["pass"], state, note, overview.get("boost"))
    file = None
    try:
        image = await asyncio.to_thread(build_pass_image, entries, overview["theme"], overview["frame"], state["per"])
        embed.set_image(url="attachment://pass.png")
        file = discord.File(io.BytesIO(image), filename="pass.png")
    except Exception:
        log.exception("Could not draw the club pass picture")
    return embed, file


async def give_pass_reward(player: Player, stats: dict, tier) -> dict:
    """Give one tier's reward. The caller holds the user lock, has put `stats` into player.extra_data and saves the player.

    Returns what happened: given, why not (note), the club and its XP, coins paid, and so on.
    """
    kind = tier.reward_type
    result = {"given": False, "note": "", "xp": 0, "club": None, "variant": "normal", "new": False, "coins": 0, "extra": ""}
    if kind == "club":
        club = tier.club
        if club is None or not club.enabled:
            result["note"] = "That club isn't available any more."
        else:
            variant = tier.club_variant if tier.club_variant in TIER_NAME else "normal"
            quantity = max(1, int(tier.club_quantity or 1))
            is_new = False
            for copy in range(quantity):
                found_new = await record_find(player, club, variant, source="club pass")
                is_new = is_new or (copy == 0 and found_new)
            result.update(given=True, club=club, variant=variant, new=is_new, quantity=quantity)
            result["xp"] = club_xp(bool(club.is_legacy), variant) * quantity
    elif kind == "coins":
        if tier.coins and settings.currency_name:
            await player.add_money(tier.coins)
            result.update(given=True, coins=tier.coins)
        else:
            result["note"] = "Coins aren't enabled."
    elif kind == "item":
        spec = SHOP_ITEMS.get(tier.item)
        quantity = max(1, int(tier.item_quantity or 1))
        data = dict(player.extra_data or {})
        inventory = get_inventory(data)
        if spec is None or spec.get("limit_week") or spec.get("limit_day") or spec.get("spotlight") or spec.get("instant"):
            result["note"] = "That item isn't available."
        elif (spec.get("once") and inventory.get(tier.item)) or already_unlocked(player.extra_data, tier.item):
            result["note"] = f"You already own the {spec['name']}."  # (the tier's compensation coins, if it has any, are paid below)
        elif spec.get("hold_max") and inventory.get(tier.item, 0) >= spec["hold_max"]:
            result["note"] = f"You already have a {spec['name']}."
        else:
            if spec.get("hold_max"):
                quantity = min(quantity, spec["hold_max"] - inventory.get(tier.item, 0))
            inventory[tier.item] = inventory.get(tier.item, 0) + quantity
            data[INVENTORY_KEY] = inventory
            player.extra_data = data
            result["given"] = True
    elif kind == "fragment":
        logo = tier.fragment_logo
        piece = (tier.fragment_piece or 0) - 1
        owned = get_fragments(player.extra_data)
        if logo is None or not 0 <= piece < FRAGMENT_COUNT:
            result["note"] = "That fragment isn't available."
        elif piece in owned.get(logo.id, []):
            result["note"] = "You already have that fragment."
        else:
            have = sorted(owned.get(logo.id, []) + [piece])
            owned[logo.id] = have
            data = dict(player.extra_data or {})
            data[FRAGMENT_KEY] = {str(logo_id): numbers for logo_id, numbers in owned.items()}
            player.extra_data = data
            result["given"] = True
            result["extra"] = f"Logo progress: {len(have)}/{FRAGMENT_COUNT} fragments."
            if len(have) >= FRAGMENT_COUNT:
                done = stats.get("logos_complete")
                done = list(done) if isinstance(done, list) else []
                if logo.id not in done:
                    done.append(logo.id)
                stats["logos_complete"] = sorted(done)
                inventory = get_inventory(data)
                inventory["prismatic_pack"] = inventory.get("prismatic_pack", 0) + FRAGMENT_COMPLETE_PACKS
                inventory["attack_chest_ultra"] = inventory.get("attack_chest_ultra", 0) + FRAGMENT_COMPLETE_CHESTS
                data[INVENTORY_KEY] = inventory
                player.extra_data = data
                reward = f"+{FRAGMENT_COMPLETE_PACKS} prismatic pack 🌈 and +{FRAGMENT_COMPLETE_CHESTS} Ultra Attack Chest 🔱"
                if settings.currency_name:
                    await player.add_money(FRAGMENT_COMPLETE_COINS)
                    result["coins"] += FRAGMENT_COMPLETE_COINS
                    reward += f" and +{coins_text(FRAGMENT_COMPLETE_COINS)}"
                result["extra"] += f"\n🏆 Logo complete! {reward}"
    elif kind == "frame":
        key = tier.frame
        if key not in FRAMES or key == "none":
            result["note"] = "That frame isn't available."
        elif await frame_lock_reason(player, key) is None:
            result["note"] = f"You already unlocked the {frame_name(key)} frame."
        else:
            granted = stats.get("pass_frames")
            granted = list(granted) if isinstance(granted, list) else []
            granted.append(key)
            stats["pass_frames"] = granted
            result["given"] = True
    if not result["given"] and tier.compensation_coins and settings.currency_name:
        await player.add_money(tier.compensation_coins)
        result["coins"] += tier.compensation_coins
        result["extra"] = f"+{coins_text(tier.compensation_coins)} instead."
    return result


async def collect_pass_rewards(user_id: int, active: bool) -> list:
    """Hand out the rewards a player has unlocked but not claimed yet.

    active=True claims the live pass (the Claim button). active=False delivers earlier passes that are no longer live,
    so players never lose what they unlocked. Returns [{number, tier, pass, result}] in the order they were given.
    """
    delivered = []
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        data = get_pass_data(player.extra_data)
        live = await active_pass()
        if active:
            passes = [live] if live is not None else []
        else:
            wanted = [int(key) for key in data["xp"] if key.isdigit() and (live is None or int(key) != live.id)]
            passes = [club_pass async for club_pass in ClubPass.objects.filter(pk__in=wanted).order_by("id")] if wanted else []
        if not passes:
            return []
        raw = (player.extra_data or {}).get(QSTATS_KEY)
        stats = dict(raw) if isinstance(raw, dict) else {}
        player.extra_data = {**(player.extra_data or {}), QSTATS_KEY: stats}
        for club_pass in passes:
            tiers = await pass_tiers(club_pass)
            state = pass_progress(club_pass, tiers, data)
            claimed = list(data["claimed"].get(str(club_pass.id), []))
            for number in state["ready"]:
                tier = tiers[number - 1]
                try:
                    result = await give_pass_reward(player, stats, tier)
                except Exception:
                    log.exception("Could not give a club pass reward")
                    continue
                claimed.append(tier.id)
                delivered.append({"number": number, "tier": tier, "pass": club_pass, "result": result})
            data["claimed"][str(club_pass.id)] = claimed
        if delivered:
            put_pass_data(player, data)
            await player.asave(update_fields=["extra_data"])
    return delivered


async def reward_message(item: dict, theme: dict, old: bool):
    """The private message for one reward: (embed, file or None)."""
    tier, result, club_pass = item["tier"], item["result"], item["pass"]
    title = f"🎁 Reward from {club_pass.name}" if old else f"🎁 Tier {item['number']} reward!"
    name = f"{reward_emoji(tier)} **{reward_name(tier)}**"
    if result["given"]:
        text = f"You got {name}!"
        if result["club"] is not None:
            text += " (New)" if result["new"] else " (Duplicate)"
            if result.get("quantity", 1) > 1:
                text += f"\nYou got **{result['quantity']} copies**."
        if tier.reward_type == "frame":
            text += f"\nWear it with /{CLUB_GROUP} frame."
        elif tier.reward_type == "item":
            where = "lottery" if tier.item in ("lottery_ticket", "gold_ticket") else "inventory" if tier.item in RC_TICKET_KEYS.values() or SHOP_ITEMS.get(tier.item, {}).get("shop") == "derby" or tier.item == "attack_box" else "shop"
            text += f"\nIt's in your inventory. Use it from /{CLUB_GROUP} {where}."
    else:
        text = f"{name}\n{result['note'] or 'This reward could not be given.'}"
    if result["extra"]:
        text += "\n" + result["extra"]
    if old:
        text += f"\n*Tier {item['number']} of the earlier pass.*"
    embed = discord.Embed(title=title, description=text, color=GOLD if result["given"] else ORANGE)
    embed.set_footer(text=club_pass.name)
    file = None
    try:
        if tier.reward_type == "club" and result["club"] is not None:
            data = await reward_data(tier)
            image = await asyncio.to_thread(build_spawn_image, data, club_kind(result["club"], result["variant"]), result["variant"])
        elif tier.reward_type == "frame" and tier.frame in FRAMES:
            image = await asyncio.to_thread(build_frame_preview, None, tier.frame, theme)
        else:
            data = await reward_data(tier)
            image = None
            if data:
                image = data
        if image:
            filename = "reward.png"
            embed.set_image(url=f"attachment://{filename}")
            file = discord.File(io.BytesIO(image), filename=filename)
    except Exception:
        log.exception("Could not draw a pass reward message")
    return embed, file


async def send_pass_rewards(interaction: discord.Interaction, items: list, theme: dict, old: bool):
    """Send each reward as its own private message."""
    for item in items:
        try:
            embed, file = await reward_message(item, theme, old)
            kwargs = {"embed": embed, "ephemeral": True}
            if file is not None:
                kwargs["file"] = file
            await interaction.followup.send(**kwargs)
        except Exception:
            log.exception("Could not send a pass reward message")


def pass_xp_of(items: list) -> int:
    return sum(int(item["result"].get("xp", 0)) for item in items)


class PassView(discord.ui.View):
    """The buttons under /club pass."""

    def __init__(self, user_id: int, ready: int):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.message = None
        self.sync(ready)

    def sync(self, ready: int):
        self.claim_button.disabled = ready <= 0
        self.claim_button.label = f"Claim rewards ({ready})" if ready else "Nothing to claim"

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your pass. Run /club pass yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Claim rewards", emoji="🎁", style=discord.ButtonStyle.success)
    async def claim_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        items = await collect_pass_rewards(self.user_id, active=True)
        xp = pass_xp_of(items)
        if xp:
            await fire_quest(self.user_id, {"kind": "pass_claim", "xp": xp}, interaction)
        overview = await pass_overview(self.user_id)
        if overview is None:
            self.sync(0)
            await interaction.edit_original_response(content="This pass is over.", embed=None, attachments=[], view=self)
        else:
            note = ""
            if items and overview["state"]["ready"]:
                note = "✨ Your rewards unlocked more tiers! Press **Claim** again."
            embed, file = await render_pass_menu(overview, note)
            self.sync(len(overview["state"]["ready"]))
            kwargs = {"embed": embed, "view": self}
            if file is not None:
                kwargs["attachments"] = [file]
            await interaction.edit_original_response(**kwargs)
        theme = overview["theme"] if overview is not None else get_theme(None)
        if items:
            await send_pass_rewards(interaction, items, theme, old=False)
        else:
            await interaction.followup.send("You have nothing to claim right now. Earn more XP by getting clubs!", ephemeral=True)

    @discord.ui.button(label="All rewards", emoji="📜", style=discord.ButtonStyle.secondary)
    async def list_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        built = await build_pass_list(self.user_id)
        if built is None:
            await interaction.response.send_message("There's no club pass right now.", ephemeral=True)
            return
        pages, make_page = built
        view = PassListView(self.user_id, pages, make_page)
        await interaction.response.send_message(embed=make_page(0), view=view if pages > 1 else discord.utils.MISSING, ephemeral=True)


async def build_pass_list(user_id: int):
    """(page count, function that makes one page) for the All rewards button, or None when no pass is live."""
    overview = await pass_overview(user_id)
    if overview is None:
        return None
    club_pass, tiers, state = overview["pass"], overview["tiers"], overview["state"]
    lines = []
    for index, tier in enumerate(tiers, 1):
        mark = "✅" if tier.id in state["claimed"] else ("🎁" if index in state["ready"] else "🔒")
        lines.append(f"{mark} **Tier {index}** ({index * state['per']} XP): {reward_text(tier)}")
    pages = max(1, math.ceil(len(lines) / PASS_LIST_PER_PAGE))

    def make_page(page: int) -> discord.Embed:
        chunk = lines[page * PASS_LIST_PER_PAGE:(page + 1) * PASS_LIST_PER_PAGE]
        embed = discord.Embed(title=f"🎟️ {club_pass.name} - all rewards", description="\n".join(chunk), color=GOLD)
        embed.set_footer(text=f"You have {state['xp']} XP (tier {state['reached']}/{state['total']}) - page {page + 1}/{pages}  -  ✅ claimed  🎁 ready  🔒 locked")
        return embed

    return pages, make_page


class PassListView(discord.ui.View):
    def __init__(self, user_id: int, pages: int, make_page):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.pages = pages
        self.make_page = make_page
        self.page = 0
        self.sync()

    def sync(self):
        self.prev_button.disabled = self.page <= 0
        self.next_button.disabled = self.page >= self.pages - 1

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your list.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Previous", style=discord.ButtonStyle.secondary)
    async def prev_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = max(0, self.page - 1)
        self.sync()
        await interaction.response.edit_message(embed=self.make_page(self.page), view=self)

    @discord.ui.button(label="Next", style=discord.ButtonStyle.secondary)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = min(self.pages - 1, self.page + 1)
        self.sync()
        await interaction.response.edit_message(embed=self.make_page(self.page), view=self)



@dataclass
class Album:
    clubs: list
    owned_ids: set
    counts: dict  # club id -> total copies
    tiers: dict  # club id -> (shiny, prismatic, cosmic, eclipse, supernova, darkvoid) copies
    groups: list
    numbers: dict
    totals: dict  # tier -> copies across all clubs
    logos: list = field(default_factory=list)  # every league logo
    group_logos: list = field(default_factory=list)  # the logo of each group (same order as groups), or None
    fragments: dict = field(default_factory=dict)  # logo id -> fragment numbers the player owns

    def tier_of(self, club_id: int) -> str:
        return best_tier(*self.tiers.get(club_id, (0, 0, 0, 0, 0, 0)))


def other_sort_key(club: Club):
    country = club.country
    if country is None:
        return (1, 0, "", club.is_legacy)  # clubs without a country go last
    return (0, country.position, country.name.lower(), club.is_legacy)


async def load_groups(player: Player) -> Album:
    rows = [
        row
        async for row in ClubOwnership.objects.filter(player=player).values_list(
            "club_id", "count", "shiny_count", "prismatic_count", "cosmic_count", "eclipse_count", "supernova_count", "darkvoid_count"
        )
    ]
    # Secret clubs are in the gallery like any other club (a "?" until you catch one)
    clubs = [club async for club in Club.objects.filter(enabled=True).select_related("family", "country").order_by("id")]
    club_ids = {club.id for club in clubs}
    counts = {row[0]: row[1] for row in rows}
    tiers = {row[0]: (row[2], row[3], row[4], row[5], row[6], row[7]) for row in rows}
    totals = {"shiny": 0, "prismatic": 0, "cosmic": 0, "eclipse": 0, "supernova": 0, "darkvoid": 0}
    for club_id, (shiny, prismatic, cosmic, eclipse, supernova, darkvoid) in tiers.items():
        if club_id in club_ids:
            totals["shiny"] += shiny
            totals["prismatic"] += prismatic
            totals["cosmic"] += cosmic
            totals["eclipse"] += eclipse
            totals["supernova"] += supernova
            totals["darkvoid"] += darkvoid
    owned_ids = set(counts)

    grouped: dict[int | None, list[Club]] = {}
    families = {}
    for club in clubs:
        grouped.setdefault(club.family_id, []).append(club)
        if club.family is not None:
            families[club.family_id] = club.family

    keys = sorted(
        (key for key in grouped if key is not None),
        key=lambda key: (families[key].position, families[key].name.lower()),
    )
    if None in grouped:
        keys.append(None)
    has_families = bool(families)

    groups = []
    for key in keys:
        # Normal clubs first, legacy clubs at the back (order otherwise unchanged). Clubs without a family
        # are first ordered by their country's position number, so same-country clubs sit together.
        # Players never see the country: it only decides the order.
        if key is None or is_other_name(families[key].name):
            members = sorted(grouped[key], key=other_sort_key)
        else:
            members = sorted(grouped[key], key=lambda club: club.is_legacy)
        if has_families:
            title = families[key].name if key is not None else NO_FAMILY_TITLE
        else:
            title = None
        owned = sum(1 for club in members if club.id in owned_ids)
        groups.append((title, members, owned, len(members)))

    numbers = {club.id: index + 1 for index, club in enumerate(clubs)}
    logos = await load_logos()
    by_family: dict = {}
    other = None
    for logo in logos:
        if logo.family_id is None:
            other = other or logo
        else:
            by_family.setdefault(logo.family_id, logo)
    group_logos = [other if key is None else by_family.get(key) for key in keys]
    return Album(
        clubs, owned_ids, counts, tiers, groups, numbers, totals, logos, group_logos, get_fragments(player.extra_data)
    )


def paginate(groups):
    """groups: list of (title or None, lines, owned, total).

    Returns (pages, family_pages). Each page is a list of text lines holding up to
    COLLECTION_PER_PAGE clubs (family headers and blank lines don't count).
    family_pages maps a family title to the index of the first page it appears on.
    """
    pages: list[list[str]] = [[]]
    family_pages: dict[str, int] = {}
    count = 0
    for title, lines, owned, total in groups:
        if title is not None:
            if count >= COLLECTION_PER_PAGE:
                pages.append([])
                count = 0
            if pages[-1]:
                pages[-1].append("")
            pages[-1].append(f"**{title}** - {owned}/{total}")
            pages[-1].append("")
            family_pages[title] = len(pages) - 1
        for line in lines:
            if count >= COLLECTION_PER_PAGE:
                pages.append([])
                count = 0
                if title is not None:
                    pages[-1].append(f"**{title}** - {owned}/{total}")
                    pages[-1].append("")
            pages[-1].append(line)
            count += 1
    return pages, family_pages


def fragment_page(logo, album: Album) -> dict:
    have = album.fragments.get(logo.id, [])
    finished_tier = None
    if len(set(have)) >= FRAGMENT_COUNT:  # all 16 fragments: the background of the rarest version you own of a club of this league
        try:
            tiers = [
                best_tier(*album.tiers.get(club.id, (0, 0, 0, 0, 0, 0)))
                for club in album.clubs
                if club.id in album.owned_ids and club.family_id == logo.family_id
            ]
            finished_tier = load_sibling("logobg").rarest(tiers)
        except Exception:
            log.exception("Could not pick the background of a finished logo")
    return {"title": logo_title(logo), "owned": len(have), "total": FRAGMENT_COUNT, "entries": [], "logo": logo, "have": have, "finished_tier": finished_tier}


GALLERY_FILTERS = (  # /club gallery show: key, name, emoji
    ("legendaries", "All Legendaries", "👑"),
    ("shiny", "Shiny", "💎"),
    ("prismatic", "Prismatic", "🌈"),
    ("cosmic", "Cosmic", "🌌"),
    ("darkvoid", "Dark Void", "⛓️"),
    ("eclipse", "Eclipse", "🌑"),
    ("supernova", "Supernova", "🔮"),
    ("legacy", "Legacy", "⭐"),
    ("secret", "Secret", "🟣"),
)
GALLERY_TIER_SLOTS = {"shiny": 0, "prismatic": 1, "cosmic": 2, "eclipse": 3, "supernova": 4, "darkvoid": 5}
LEGENDARY_TIERS = ("supernova", "eclipse", "darkvoid", "cosmic", "prismatic")  # what the All Legendaries filter puts together, rarest first


def legendary_tier_of(album: Album, club_id: int) -> str | None:
    """The rarest of the legendary versions (prismatic, cosmic, dark void, eclipse, supernova) the player owns of a club."""
    owned = album.tiers.get(club_id, (0, 0, 0, 0, 0, 0))
    return next((tier for tier in LEGENDARY_TIERS if owned[GALLERY_TIER_SLOTS[tier]] > 0), None)


def gallery_filter_match(album: Album, club: Club, key: str) -> bool:
    """Does the player own this club in the version (or kind) the gallery is filtered by?"""
    if club.id not in album.owned_ids:
        return False
    if key == "legendaries":
        return legendary_tier_of(album, club.id) is not None
    if key == "legacy":
        return bool(club.is_legacy)
    if key == "secret":
        return bool(club.is_secret)
    return album.tiers.get(club.id, (0, 0, 0, 0, 0, 0))[GALLERY_TIER_SLOTS[key]] > 0


def build_filtered_gallery(album: Album, key: str):
    """The gallery with only the clubs you own in one version, all together in the usual order (by family, then country), with no gaps.

    Returns (pages, family_pages, count). A club is drawn in the version you filtered by (the best version you own for Legacy and Secret)."""
    name = next(item[1] for item in GALLERY_FILTERS if item[0] == key)
    entries = []
    family_starts: list = []  # (family title, index of its first club)
    for title, members, _owned, _total in album.groups:
        first = len(entries)
        for club in members:
            if not gallery_filter_match(album, club, key):
                continue
            entries.append(
                (
                    club,
                    True,
                    legendary_tier_of(album, club.id) if key == "legendaries" else key if key in GALLERY_TIER_SLOTS else album.tier_of(club.id),
                    album.numbers[club.id],
                    sum(album.tiers.get(club.id, (0, 0, 0, 0, 0, 0))[GALLERY_TIER_SLOTS[t]] for t in LEGENDARY_TIERS) if key == "legendaries" else album.tiers.get(club.id, (0, 0, 0, 0, 0, 0))[GALLERY_TIER_SLOTS[key]] if key in GALLERY_TIER_SLOTS else album.counts.get(club.id, 0),  # a version filter counts only that version's copies
                    owned_tiers(*album.tiers.get(club.id, (0, 0, 0, 0, 0, 0))),
                )
            )
        if title is not None and len(entries) > first:
            family_starts.append((title, first))
    pages = []
    for start in range(0, len(entries), GALLERY_PER_PAGE):
        pages.append(
            {
                "title": "Legendary clubs" if key == "legendaries" else f"{name} clubs",
                "owned": len(entries),
                "total": len(entries),
                "count_text": str(len(entries)),
                "entries": entries[start : start + GALLERY_PER_PAGE],
            }
        )
    family_pages = {title: first // GALLERY_PER_PAGE for title, first in family_starts}
    return pages, family_pages, len(entries)


def build_gallery_pages(album: Album, frames=None):
    """The gallery pages. `frames` is [(frame key, unlocked)] for the frame badge pages at the end (none if left out)."""
    pages = []
    family_pages: dict[str, int] = {}
    group_logos = album.group_logos or [None] * len(album.groups)
    for (title, members, owned, total), group_logo in zip(album.groups, group_logos):
        entries = [
            (
                club,
                club.id in album.owned_ids,
                album.tier_of(club.id),
                album.numbers[club.id],
                album.counts.get(club.id, 0),
                owned_tiers(*album.tiers.get(club.id, (0, 0, 0, 0, 0, 0))),
            )
            for club in members
        ]
        if title is not None:
            family_pages[title] = len(pages)
        for start in range(0, len(entries), GALLERY_PER_PAGE):
            pages.append(
                {
                    "title": title or "Club album",
                    "owned": owned,
                    "total": total,
                    "entries": entries[start : start + GALLERY_PER_PAGE],
                }
            )
        if group_logo is not None:  # the family's league logo is the last page of the family
            pages.append(fragment_page(group_logo, album))
    shown = {id(logo) for logo in group_logos if logo is not None}
    for logo in album.logos:  # a logo whose family has no clubs (or a second "other" logo) still gets a page at the end
        if id(logo) not in shown:
            pages.append(fragment_page(logo, album))
    if frames:
        unlocked = sum(1 for _key, have in frames if have)
        family_pages["Frames"] = len(pages)
        for start in range(0, len(frames), GALLERY_PER_PAGE):
            pages.append(
                {"title": "Frames", "owned": unlocked, "total": len(frames), "entries": [], "frames": frames[start : start + GALLERY_PER_PAGE]}
            )
    return pages, family_pages


def progress_text(owned: int, total: int, legacy_owned: int, legacy_total: int, totals: dict | None = None) -> str:
    percent = round(owned / total * 100, 1) if total else 0
    text = f"**{owned}/{total}** clubs found ({percent}%)"
    if totals is not None:
        text += f" · 💎={totals['shiny']}"
        if totals["prismatic"]:
            text += f" · 🌈={totals['prismatic']}"
        if totals["cosmic"]:
            text += f" · 🌌={totals['cosmic']}"
        if totals.get("darkvoid"):
            text += f" · ⛓️={totals['darkvoid']}"
        if totals.get("eclipse"):
            text += f" · 🌑={totals['eclipse']}"
        if totals.get("supernova"):
            text += f" · 🔮={totals['supernova']}"
    if legacy_total:
        legacy_percent = round(legacy_owned / legacy_total * 100, 1)
        text += f"\nLegacy completion: {legacy_percent}%"
    return text


def win_text(user, club: Club, tier: str, is_new: bool, label: str = "") -> str:
    if label:
        text = f"🎉 {user.mention} got {label}! It was **{club.name}**."
    else:
        text = f"🎉 {user.mention} got it! It was **{club.name}**."
    if is_new:
        text += " (New)"
    if club.featured:
        text += " (Featured Club🔥)"
    if club.is_secret:
        text += " ||Secret Club||"
    if tier != "normal":
        text += f" ({TIER_NAME[tier]}{TIER_EMOJI[tier]})"
    return text


class AnswerModal(discord.ui.Modal, title="Which club is this?"):
    answer = discord.ui.TextInput(label="Club name", placeholder="Type your answer", max_length=100)

    def __init__(self, quiz: "QuizView"):
        super().__init__()
        self.quiz = quiz

    async def on_submit(self, interaction: discord.Interaction):
        quiz = self.quiz
        user = interaction.user

        if quiz.finished:
            await quiz.too_late(interaction)
            return
        if user.id in quiz.wrong_users:
            await interaction.response.send_message("You already guessed wrong on this one.", ephemeral=True)
            return

        guess = normalise(self.answer.value)
        if guess and guess in quiz.answers:
            prize = quiz.current_reward(user.id)  # worked out the moment the answer arrives (blur rounds pay by time)
            quiz.finished = True
            quiz.winner = user.mention
            quiz.stop()
            await interaction.response.defer()
            player, _ = await Player.objects.aget_or_create(discord_id=user.id)
            is_new = False
            try:
                is_new = await record_find(player, quiz.club, quiz.tier, source="catch")
            except Exception:
                log.exception("Could not save club ownership")
            text = win_text(user, quiz.club, quiz.tier, is_new)
            if settings.currency_name:
                await player.add_money(prize)
                text += f" +{prize} {settings.currency_name}."
            await interaction.followup.send(text)
            quiz.embed.color = GREEN
            await quiz.close(quiz.embed)
            await fire_quest(
                user.id,
                catch_event(quiz.club, quiz.tier, is_new, quiz.hard, answer_seconds(interaction, quiz.message), blur=quiz.mode == "blur", palette=quiz.mode == "palette", mode=quiz.mode),
                interaction,
            )
        else:
            quiz.wrong_users.add(user.id)
            await interaction.response.send_message(
                f"❌ {user.mention} guessed wrong and is out for this round.",
                allowed_mentions=discord.AllowedMentions.none(),
            )

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error in club guess", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("Something went wrong.", ephemeral=True)


class QuizView(discord.ui.View):
    def __init__(
        self,
        club: Club,
        tier: str,
        answers: set[str],
        embed: discord.Embed,
        starter_id: int,
        reward: int,
        timeout: float = GUESS_TIME,
        hard: bool = False,
    ):
        super().__init__(timeout=timeout)
        self.club = club
        self.tier = tier
        self.answers = answers
        self.embed = embed
        self.starter_id = starter_id
        self.reward = reward
        self.finished = False
        self.hint_used = False
        self.winner: str | None = None
        self.wrong_users: set[int] = set()
        self.message = None
        self.hard = hard
        self.mode = "club"  # which /guess mode this round is (the quests count wins per mode)
        if hard:
            self.remove_item(self.hint_button)  # no hints in piece mode

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await interaction.client.blacklist_check(interaction)

    def current_reward(self, user_id: int) -> int:
        return self.reward

    async def too_late(self, interaction: discord.Interaction):
        if self.winner:
            text = f"⏱️ {interaction.user.mention}, too late! {self.winner} already got it."
        else:
            text = f"⏱️ {interaction.user.mention}, this round is already over."
        await interaction.response.send_message(text, allowed_mentions=discord.AllowedMentions.none())

    async def close(self, embed: discord.Embed | None = None):
        for child in self.children:
            child.disabled = True
        if self.message is None:
            return
        try:
            if embed is None:
                await self.message.edit(view=self)
            else:
                await self.message.edit(embed=embed, view=self)
        except discord.HTTPException:
            pass

    async def on_timeout(self):
        if self.finished:
            return
        self.finished = True
        self.embed.title = "The Club Got Away!"
        self.embed.description = f"Nobody got it in time. It was **{self.club.name}**."
        self.embed.color = RED
        await self.close(self.embed)

    @discord.ui.button(label="Answer", style=discord.ButtonStyle.primary)
    async def answer_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            await self.too_late(interaction)
            return
        if interaction.user.id in self.wrong_users:
            await interaction.response.send_message("You already guessed wrong on this one.", ephemeral=True)
            return
        await interaction.response.send_modal(AnswerModal(self))

    @discord.ui.button(label="Hint", style=discord.ButtonStyle.secondary)
    async def hint_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            await self.too_late(interaction)
            return
        if self.hint_used:
            await interaction.response.send_message("The hint has already been shown.", ephemeral=True)
            return
        self.hint_used = True
        button.disabled = True
        self.embed.add_field(
            name="Hint", value=f"Family: **{club_family_name(self.club)}**\n`{make_hint(self.club.name)}`", inline=False
        )
        await interaction.response.edit_message(embed=self.embed, view=self)

    @discord.ui.button(label="Skip", style=discord.ButtonStyle.danger)
    async def skip_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            await self.too_late(interaction)
            return
        if interaction.user.id != self.starter_id:
            await interaction.response.send_message("Only the person who started this round can skip it.", ephemeral=True)
            return
        self.finished = True
        self.stop()
        self.embed.color = RED
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(embed=self.embed, view=self)


class RevealQuizView(QuizView):
    """A picture round (palette, piece, silhouette, zoom, scramble). When it ends (a win, a skip or time running out) the message shows
    the answer and the club's real picture instead of the puzzle picture."""

    def __init__(self, club: Club, tier: str, answers: set[str], embed: discord.Embed, starter_id: int, reward: int, reveal_image: bytes, mode: str, timeout: float, hint: bool = True, legacy_hint: bool = False):
        super().__init__(club, tier, answers, embed, starter_id, reward, timeout=timeout, hard=(mode == "piece"))
        self.mode = mode
        self.reveal_image = reveal_image
        self.revealed = False
        self.legacy_hint = legacy_hint
        if not hint and not self.hard:
            self.remove_item(self.hint_button)

    def reveal_file(self) -> discord.File:
        return discord.File(io.BytesIO(self.reveal_image), filename="club_reveal.png")

    async def close(self, embed: discord.Embed | None = None):
        for child in self.children:
            child.disabled = True
        if self.message is None:
            return
        try:
            if embed is None:
                await self.message.edit(view=self)
                return
            if self.winner:
                embed.description = f"It was **{self.club.name}**! {self.winner} got it first."
            embed.set_image(url="attachment://club_reveal.png")
            await self.message.edit(embed=embed, view=self, attachments=[self.reveal_file()])
            self.revealed = True
        except discord.HTTPException:
            pass

    @discord.ui.button(label="Hint", style=discord.ButtonStyle.secondary)
    async def hint_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            await self.too_late(interaction)
            return
        if self.hint_used:
            await interaction.response.send_message("The hint has already been shown.", ephemeral=True)
            return
        self.hint_used = True
        button.disabled = True
        value = f"Family: **{club_family_name(self.club)}**\n`{make_hint(self.club.name)}`"
        if self.legacy_hint:
            value += "\n" + ("This **IS** a legacy club." if self.club.is_legacy else "This is **NOT** a legacy club.")
        self.embed.add_field(name="Hint", value=value, inline=False)
        await interaction.response.edit_message(embed=self.embed, view=self)

    @discord.ui.button(label="Skip", style=discord.ButtonStyle.danger)
    async def skip_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            await self.too_late(interaction)
            return
        if interaction.user.id != self.starter_id:
            await interaction.response.send_message("Only the person who started this round can skip it.", ephemeral=True)
            return
        self.finished = True
        self.stop()
        self.embed.title = "Skipped!"
        self.embed.description = f"It was **{self.club.name}**."
        self.embed.color = RED
        self.embed.set_image(url="attachment://club_reveal.png")
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(embed=self.embed, view=self, attachments=[self.reveal_file()])
        self.revealed = True


class PaletteQuizView(RevealQuizView):
    """A /guess palette round: the picture is a pie chart of the logo's colours."""

    def __init__(self, club: Club, answers: set[str], embed: discord.Embed, starter_id: int, reward: int, reveal_image: bytes):
        super().__init__(club, "normal", answers, embed, starter_id, reward, reveal_image, "palette", PALETTE_TIME, legacy_hint=True)


class ZoomQuizView(RevealQuizView):
    """A /guess zoom round: the picture starts as a close-up and zooms out every few seconds (no speed bonus, the prize is flat)."""

    def __init__(self, club: Club, answers: set[str], embed: discord.Embed, starter_id: int, reward: int, reveal_image: bytes, frames: list):
        super().__init__(club, "normal", answers, embed, starter_id, reward, reveal_image, "zoom", ZOOM_TIME)
        self.frames = frames
        self.started = time.monotonic()
        self.task: asyncio.Task | None = None

    def start_animation(self):
        self.task = asyncio.create_task(self.animate())

    async def close(self, embed: discord.Embed | None = None):
        if self.task is not None and self.task is not asyncio.current_task():
            self.task.cancel()
        await super().close(embed)

    async def animate(self):
        try:
            for step in range(1, len(self.frames)):
                await asyncio.sleep(max(0.0, self.started + step * ZOOM_STEP_SECONDS - time.monotonic()))
                if self.finished or self.message is None:
                    return
                await self.message.edit(embed=self.embed, attachments=[discord.File(io.BytesIO(self.frames[step]), filename="club.png")])
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("Could not zoom out the round picture", exc_info=True)


class BlurQuizView(QuizView):
    """A /guess blur round: the picture sharpens every few seconds and the prize shrinks with it."""

    def __init__(self, club: Club, tier: str, answers: set[str], embed: discord.Embed, starter_id: int, data: bytes, intro: str):
        super().__init__(club, tier, answers, embed, starter_id, 0, timeout=BLUR_TIME)
        self.mode = "blur"
        self.remove_item(self.hint_button)  # no hints in blur mode
        self.data = data
        self.intro = intro
        self.started = time.monotonic()
        self.task: asyncio.Task | None = None

    def current_reward(self, user_id: int) -> int:
        """The prize right now: it follows the time the answer was submitted, not the picture on screen."""
        return blur_reward(self.club, self.tier, blur_percent(time.monotonic() - self.started))

    def round_text(self, percent: int) -> str:
        pay = ""
        if settings.currency_name:
            pay = f" It pays **{blur_reward(self.club, self.tier, percent)} {settings.currency_name}** if you answer right now, and less as it clears."
        return f"{self.intro}Which club is this? It gets clearer every {BLUR_STEP_SECONDS} seconds.\n🔍 Blur: **{percent}%**.{pay}\nOne wrong guess and you're out for this round."

    def start_animation(self):
        self.task = asyncio.create_task(self.animate())

    async def animate(self):
        try:
            kind = club_kind(self.club, self.tier)
            for step in range(1, BLUR_STEPS + 1):
                await asyncio.sleep(max(0.0, self.started + step * BLUR_STEP_SECONDS - time.monotonic()))
                if self.finished or self.message is None:
                    return
                percent = 100 - step * (100 // BLUR_STEPS)
                image = await asyncio.to_thread(build_spawn_image, self.data, kind, self.tier, BLUR_MAX_RADIUS * percent / 100)
                if self.finished:
                    return
                self.embed.description = self.round_text(percent)
                await self.message.edit(embed=self.embed, attachments=[discord.File(io.BytesIO(image), filename="club.png")])
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("Could not sharpen the blur round picture", exc_info=True)


class TwinAnswerModal(discord.ui.Modal):
    answer = discord.ui.TextInput(label="Club name", placeholder="Type your answer", max_length=100)

    def __init__(self, quiz: "TwinQuizView", index: int):
        super().__init__(title=f"Which club is {index + 1} ({quiz.sides[index]})?")
        self.quiz = quiz
        self.index = index

    async def on_submit(self, interaction: discord.Interaction):
        quiz = self.quiz
        index = self.index
        user = interaction.user
        club = quiz.clubs[index]
        tier = quiz.tiers[index]
        side = quiz.sides[index].lower()

        if quiz.finished or quiz.solved[index] is not None:
            await quiz.too_late(interaction, index)
            return
        if user.id in quiz.wrong_users[index]:
            await interaction.response.send_message("You already guessed wrong on this one.", ephemeral=True)
            return

        guess = normalise(self.answer.value)
        if guess and guess in quiz.answers[index]:
            quiz.solved[index] = user.mention
            await interaction.response.defer()
            player, _ = await Player.objects.aget_or_create(discord_id=user.id)
            is_new = False
            try:
                is_new = await record_find(player, club, tier, source="catch")
            except Exception:
                log.exception("Could not save club ownership")
            text = win_text(user, club, tier, is_new, label=f"the {side} club ({index + 1})")
            if settings.currency_name:
                reward = club_reward(club, tier)
                await player.add_money(reward)
                text += f" +{reward} {settings.currency_name}."
            await interaction.followup.send(text)
            await quiz.after_solve(index)
            quiz.catches[user.id] = quiz.catches.get(user.id, 0) + 1
            await fire_quest(user.id, catch_event(club, tier, is_new, False, answer_seconds(interaction, quiz.message), mode="club"), interaction)
            await fire_quest(user.id, {"kind": "round", "size": len(quiz.clubs), "caught": quiz.catches[user.id]}, interaction)
        else:
            quiz.wrong_users[index].add(user.id)
            others = [
                other
                for other in range(len(quiz.clubs))
                if other != index and quiz.solved[other] is None and user.id not in quiz.wrong_users[other]
            ]
            tail = ""
            if not quiz.finished and others:
                tail = " They can still try the other club." if len(others) == 1 else " They can still try the other clubs."
            await interaction.response.send_message(
                f"❌ {user.mention} guessed wrong on the {side} club ({index + 1}) and is out for that one.{tail}",
                allowed_mentions=discord.AllowedMentions.none(),
            )

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error in twin guess", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("Something went wrong.", ephemeral=True)


class TwinQuizView(discord.ui.View):
    """A round with 2 or 3 clubs at once. Each club has its own Answer and Hint buttons."""

    def __init__(self, clubs, tiers, answers, embed: discord.Embed, starter_id: int, intro: str, timeout: float):
        super().__init__(timeout=timeout)
        count = len(clubs)
        self.clubs = clubs
        self.tiers = tiers
        self.answers = answers
        self.embed = embed
        self.starter_id = starter_id
        self.intro = intro
        self.sides = side_names(count)
        self.finished = False
        self.solved: list[str | None] = [None] * count
        self.hints: list[str | None] = [None] * count
        self.wrong_users: list[set[int]] = [set() for _ in range(count)]
        self.catches: dict[int, int] = {}
        self.message = None
        self.answer_items = []
        self.hint_items = []

        def answer_callback(index):
            async def callback(interaction: discord.Interaction):
                await self.answer_pressed(interaction, index)

            return callback

        def hint_callback(index):
            async def callback(interaction: discord.Interaction):
                await self.hint_pressed(interaction, index)

            return callback

        for index in range(count):
            button = discord.ui.Button(label=f"Answer {index + 1}", style=discord.ButtonStyle.primary, row=0)
            button.callback = answer_callback(index)
            self.answer_items.append(button)
            self.add_item(button)
        for index in range(count):
            button = discord.ui.Button(label=f"Hint {index + 1}", style=discord.ButtonStyle.secondary, row=1)
            button.callback = hint_callback(index)
            self.hint_items.append(button)
            self.add_item(button)
        skip = discord.ui.Button(label="Skip", style=discord.ButtonStyle.danger, row=1)
        skip.callback = self.skip_pressed
        self.add_item(skip)

    def render(self, with_intro: bool = True, reveal: bool = False) -> str:
        lines = [self.intro, ""] if with_intro else []
        for index, club in enumerate(self.clubs):
            label = f"**{index + 1} ({self.sides[index]})**"
            extra = ""
            if club.featured:
                extra += " 🔥 Featured"
            if self.tiers[index] != "normal":
                extra += f" {TIER_EMOJI[self.tiers[index]]} {TIER_NAME[self.tiers[index]]}"
            if self.solved[index]:
                lines.append(f"✅ {label}: **{club.name}** - {self.solved[index]}{extra}")
            elif reveal:
                lines.append(f"⏰ {label}: **{club.name}**{extra}")
            elif self.hints[index]:
                lines.append(f"❓ {label}: Family **{club_family_name(club)}** • `{self.hints[index]}`{extra}")
            else:
                lines.append(f"❓ {label}: ???{extra}")
        return "\n".join(lines)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await interaction.client.blacklist_check(interaction)

    async def too_late(self, interaction: discord.Interaction, index: int | None = None):
        if index is not None and self.solved[index]:
            text = (
                f"⏱️ {interaction.user.mention}, too late! "
                f"{self.solved[index]} already got the {self.sides[index].lower()} club."
            )
        else:
            text = f"⏱️ {interaction.user.mention}, this round is already over."
        await interaction.response.send_message(text, allowed_mentions=discord.AllowedMentions.none())

    async def close(self, embed: discord.Embed | None = None):
        for child in self.children:
            child.disabled = True
        if self.message is None:
            return
        try:
            if embed is None:
                await self.message.edit(view=self)
            else:
                await self.message.edit(embed=embed, view=self)
        except discord.HTTPException:
            pass

    async def after_solve(self, index: int):
        self.answer_items[index].disabled = True
        self.hint_items[index].disabled = True
        if all(self.solved):
            self.finished = True
            self.stop()
            self.embed.title = "All clubs found!"
            self.embed.color = GREEN
            self.embed.description = self.render(with_intro=False)
            await self.close(self.embed)
            return
        self.embed.description = self.render()
        if self.message is not None:
            try:
                await self.message.edit(embed=self.embed, view=self)
            except discord.HTTPException:
                pass

    async def on_timeout(self):
        if self.finished:
            return
        self.finished = True
        if any(self.solved):
            self.embed.title = "Time's up!"
            self.embed.color = ORANGE
        else:
            self.embed.title = "The Clubs Got Away!"
            self.embed.color = RED
        self.embed.description = self.render(with_intro=False, reveal=True)
        await self.close(self.embed)

    async def answer_pressed(self, interaction: discord.Interaction, index: int):
        if self.finished or self.solved[index] is not None:
            await self.too_late(interaction, index)
            return
        if interaction.user.id in self.wrong_users[index]:
            await interaction.response.send_message("You already guessed wrong on this one.", ephemeral=True)
            return
        await interaction.response.send_modal(TwinAnswerModal(self, index))

    async def hint_pressed(self, interaction: discord.Interaction, index: int):
        if self.finished or self.solved[index] is not None:
            await self.too_late(interaction, index)
            return
        if self.hints[index]:
            await interaction.response.send_message("That hint has already been shown.", ephemeral=True)
            return
        self.hints[index] = make_hint(self.clubs[index].name)
        self.hint_items[index].disabled = True
        self.embed.description = self.render()
        await interaction.response.edit_message(embed=self.embed, view=self)

    async def skip_pressed(self, interaction: discord.Interaction):
        if self.finished:
            await self.too_late(interaction)
            return
        if interaction.user.id != self.starter_id:
            await interaction.response.send_message("Only the person who started this round can skip it.", ephemeral=True)
            return
        self.finished = True
        self.stop()
        self.embed.color = ORANGE if any(self.solved) else RED
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(embed=self.embed, view=self)


class PageModal(discord.ui.Modal, title="Jump to"):
    page = discord.ui.TextInput(label="Page number", placeholder="e.g. 3", required=False, max_length=5)

    def __init__(self, collection: "PagedView"):
        super().__init__()
        self.collection = collection
        self.family = None
        if collection.family_pages:
            self.family = discord.ui.TextInput(
                label="OR family name", placeholder="e.g. Italy", required=False, max_length=100
            )
            self.add_item(self.family)

    async def on_submit(self, interaction: discord.Interaction):
        collection = self.collection
        family_text = self.family.value.strip() if self.family is not None else ""
        page_text = self.page.value.strip()

        if family_text:
            wanted = normalise(family_text)
            titles = list(collection.family_pages)
            matches = [title for title in titles if normalise(title) == wanted]
            if not matches and wanted:
                matches = [title for title in titles if wanted in normalise(title)]
            if not matches:
                names = ", ".join(titles)[:1500]
                await interaction.response.send_message(
                    f"I couldn't find that family. Families: {names}", ephemeral=True
                )
                return
            collection.page = collection.family_pages[matches[0]]
        elif page_text:
            try:
                number = int(page_text)
            except ValueError:
                await interaction.response.send_message("Please enter a number.", ephemeral=True)
                return
            if number < 1 or number > collection.pages:
                await interaction.response.send_message(
                    f"Pick a page between 1 and {collection.pages}.", ephemeral=True
                )
                return
            collection.page = number - 1
        else:
            await interaction.response.send_message("Fill in a page number or a family name.", ephemeral=True)
            return

        await collection.show(interaction)

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error in page jump", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("Something went wrong.", ephemeral=True)


class PagedView(discord.ui.View):
    def __init__(self, user_id: int, pages: int, family_pages: dict[str, int]):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.pages = max(1, pages)
        self.family_pages = family_pages
        self.page = 0
        self.message = None
        self.update_buttons()

    def update_buttons(self):
        self.first_button.disabled = self.page <= 0
        self.prev_button.disabled = self.page <= 0
        self.next_button.disabled = self.page >= self.pages - 1
        self.goto_button.disabled = self.pages <= 1
        self.last_button.disabled = self.page >= self.pages - 1

    async def show(self, interaction: discord.Interaction):
        raise NotImplementedError

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your collection. Run the command yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="«", style=discord.ButtonStyle.secondary)
    async def first_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = 0
        await self.show(interaction)

    @discord.ui.button(label="Previous", style=discord.ButtonStyle.secondary)
    async def prev_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = max(0, self.page - 1)
        await self.show(interaction)

    @discord.ui.button(label="Next", style=discord.ButtonStyle.secondary)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = min(self.pages - 1, self.page + 1)
        await self.show(interaction)

    @discord.ui.button(label="Jump to", style=discord.ButtonStyle.primary)
    async def goto_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(PageModal(self))

    @discord.ui.button(label="»", style=discord.ButtonStyle.secondary)
    async def last_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = self.pages - 1
        await self.show(interaction)


class CollectionView(PagedView):
    def __init__(self, user_id, page_lines, family_pages, owned, total, legacy_owned, legacy_total, title="Club collection"):
        super().__init__(user_id, len(page_lines), family_pages)
        self.page_lines = page_lines
        self.progress = progress_text(owned, total, legacy_owned, legacy_total)
        self.title = title
        self.inventory = ""  # a small line about packs and tokens in your inventory

    def make_embed(self) -> discord.Embed:
        chunk = self.page_lines[self.page] if self.page_lines else []
        header = self.progress + (f"\n{self.inventory}" if self.inventory else "")
        embed = discord.Embed(title=self.title, description=header + "\n\n" + "\n".join(chunk))
        embed.set_footer(text=f"Page {self.page + 1}/{self.pages}")
        return embed

    async def show(self, interaction: discord.Interaction):
        self.update_buttons()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)


class GalleryView(PagedView):
    def __init__(
        self, user_id, pages_data, family_pages, theme, owned, total, legacy_owned, legacy_total, totals, album_title, progress=None
    ):
        super().__init__(user_id, len(pages_data), family_pages)
        self.pages_data = pages_data
        self.theme = theme
        self.album_title = album_title
        self.progress = progress or progress_text(owned, total, legacy_owned, legacy_total, totals)

    async def render(self):
        page = self.pages_data[self.page]
        images = {}
        if page.get("logo") is not None and page["have"]:
            try:
                images["logo"] = await asyncio.to_thread(read_logo_image, page["logo"])
            except Exception:
                log.exception("Could not load the league logo")
        for club, owned, *_ in page["entries"]:
            if owned:
                try:
                    images[club.id] = await asyncio.to_thread(read_image, club)
                except Exception:
                    log.exception("Could not load the image for club %s", club.name)
        png = await asyncio.to_thread(build_gallery_page, page, images, self.theme, self.album_title)
        embed = discord.Embed(title="Club gallery", description=self.progress)
        embed.set_image(url="attachment://gallery.png")
        embed.set_footer(text=f"Page {self.page + 1}/{self.pages}")
        return embed, discord.File(io.BytesIO(png), filename="gallery.png")

    async def show(self, interaction: discord.Interaction):
        self.update_buttons()
        await interaction.response.defer()
        embed, file = await self.render()
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)


class GraveyardView(PagedView):
    def __init__(self, user_id, pages_data, family_pages, album_title, clubs, copies):
        super().__init__(user_id, len(pages_data), family_pages)
        self.pages_data = pages_data
        self.album_title = album_title
        self.clubs = clubs
        self.copies = copies

    async def render(self):
        page = self.pages_data[self.page]
        images = {}
        for club, *_ in page["entries"]:
            try:
                images[club.id] = await asyncio.to_thread(read_image, club)
            except Exception:
                log.exception("Could not load the image for club %s", club.name)
        png = await asyncio.to_thread(build_graveyard_page, page, images)
        embed = discord.Embed(
            title="⚰️ Graveyard",
            description=f"**{self.copies}** club{'s' if self.copies != 1 else ''} laid to rest on the altar ({self.clubs} different)",
            color=discord.Color.from_rgb(150, 30, 42),
        )
        embed.set_image(url="attachment://graveyard.png")
        embed.set_footer(text=f"Page {self.page + 1}/{self.pages} · x = copies sacrificed")
        return embed, discord.File(io.BytesIO(png), filename="graveyard.png")

    async def show(self, interaction: discord.Interaction):
        self.update_buttons()
        await interaction.response.defer()
        embed, file = await self.render()
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)


class RankupView(discord.ui.View):
    def __init__(self, user_id: int, club_id: int, target: str):
        super().__init__(timeout=45)
        self.user_id = user_id
        self.club_id = club_id
        self.target = target  # "shiny" (from normal copies) or "prismatic" (from shiny copies)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your rank up.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Rank up", style=discord.ButtonStyle.success)
    async def confirm_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.defer()
        tier = self.target
        async with user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            rows = ClubOwnership.objects.filter(player=player, club_id=self.club_id, club__enabled=True)
            in_auctions = (await listed_copies(player, self.club_id)).get((self.club_id, "shiny" if tier == "prismatic" else "normal"), 0)
            if tier == "prismatic":
                changed = await rows.filter(shiny_count__gte=PRISMATIC_COST + in_auctions).aupdate(
                    count=F("count") - (PRISMATIC_COST - 1),
                    shiny_count=F("shiny_count") - PRISMATIC_COST,
                    prismatic_count=F("prismatic_count") + 1,
                )
            else:
                changed = await rows.filter(
                    count__gte=F("shiny_count") + F("prismatic_count") + F("cosmic_count") + F("eclipse_count") + F("supernova_count") + F("darkvoid_count") + RANKUP_COST + in_auctions
                ).aupdate(count=F("count") - (RANKUP_COST - 1), shiny_count=F("shiny_count") + 1)

        if not changed:
            await interaction.edit_original_response(
                content="You no longer have enough copies of that club." + (" Copies that are up for auction can't be used." if in_auctions else ""), view=None
            )
            return

        row = await ClubOwnership.objects.filter(player=player, club_id=self.club_id).select_related("club").afirst()
        club = row.club
        emoji = TIER_EMOJI[tier]
        await interaction.edit_original_response(content=f"Ranked up! {emoji}", view=None)

        try:
            async with user_lock(self.user_id):
                crafter, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
                data = dict(crafter.extra_data or {})
                crafts = dict(data.get(CRAFTS_KEY) or {})
                crafts[str(self.club_id)] = int(crafts.get(str(self.club_id), 0) or 0) + 1
                data[CRAFTS_KEY] = crafts
                crafter.extra_data = data
                await crafter.asave(update_fields=["extra_data"])
        except Exception:
            log.exception("Could not count a craft")
        marks = club_mark(club)
        used = f"{PRISMATIC_COST} shiny copies" if tier == "prismatic" else f"{RANKUP_COST} normal copies"
        extras = tier_counts_text(row.shiny_count, row.prismatic_count, row.cosmic_count, row.eclipse_count, row.supernova_count, row.darkvoid_count)
        embed = discord.Embed(
            title="Rank up!",
            description=(
                f"{marks}**{club.name}** is now {TIER_NAME[tier].lower()}! ({TIER_NAME[tier]}{emoji})\n"
                f"Used {used}. You now have x{row.count} in total, including {extras}."
            ),
            color=TIER_COLOR[tier],
        )
        file = None
        try:
            data = await asyncio.to_thread(read_image, club)
            image = await asyncio.to_thread(build_spawn_image, data, tier, tier)
            embed.set_image(url="attachment://rankup.png")
            file = discord.File(io.BytesIO(image), filename="rankup.png")
        except Exception:
            log.exception("Could not draw the rank up image")

        if file is not None:
            await interaction.followup.send(embed=embed, file=file)
        else:
            await interaction.followup.send(embed=embed)
        if tier == "shiny":  # a shiny made by ranking up ticks that club's shiny bingo tile
            try:
                await load_sibling("bingo").on_gain(player, club.id, "shiny", "rankup")
            except Exception:
                log.exception("Could not tick bingo after a rank up")
        await fire_quest(self.user_id, {"kind": "rankup", "tier": tier, "xp": club_xp(bool(club.is_legacy), tier)}, interaction)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="Cancelled.", view=None)


RANKUP_ALL_LINES = 10  # clubs listed on the "rank up all" confirmation


async def rankup_plan(player: Player, target: str) -> list:
    """[(ownership row, rank-ups it can do now)] for a "rank up all clubs" to `target`. Copies up for auction never count."""
    listed = await listed_copies(player)
    plan = []
    async for row in ClubOwnership.objects.filter(player=player, club__enabled=True).select_related("club").order_by("club__name"):
        if target == "prismatic":
            spare = row.shiny_count - listed.get((row.club_id, "shiny"), 0)
            times = spare // PRISMATIC_COST
        else:
            normal = row.count - row.shiny_count - row.prismatic_count - row.cosmic_count - row.eclipse_count - row.supernova_count - row.darkvoid_count
            times = (normal - listed.get((row.club_id, "normal"), 0)) // RANKUP_COST
        if times > 0:
            plan.append((row, times))
    return plan


def rankup_plan_text(plan: list, target: str) -> str:
    """The summary of a plan: how many clubs and rank-ups, the copies it uses, and the first few clubs."""
    cost = PRISMATIC_COST if target == "prismatic" else RANKUP_COST
    ranks = sum(times for _, times in plan)
    lines = [f"{club_mark(row.club)}**{row.club.name}** x{times}" for row, times in plan[:RANKUP_ALL_LINES]]
    if len(plan) > RANKUP_ALL_LINES:
        lines.append(f"...and {len(plan) - RANKUP_ALL_LINES} more")
    kind = "shiny copies" if target == "prismatic" else "normal copies"
    return (
        f"Make **{ranks}** {TIER_EMOJI[target]} {target} club{'s' if ranks != 1 else ''} from **{len(plan)}** club{'s' if len(plan) != 1 else ''}? "
        f"This uses **{ranks * cost}** {kind}.\n" + "\n".join(lines)
    )


RANKUP_PUBLIC_LIMIT = 3800  # characters of club names in the public result of "rank up all" (an embed holds 4096)


class RankupAllView(discord.ui.View):
    """Confirm "rank up all clubs": every club that has enough spare copies is ranked up as many times as it can."""

    def __init__(self, user_id: int, target: str):
        super().__init__(timeout=45)
        self.user_id = user_id
        self.target = target

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your rank up.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Rank up all", style=discord.ButtonStyle.success)
    async def confirm_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.defer()
        tier = self.target
        done: list = []  # (club, times)
        async with user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            plan = await rankup_plan(player, tier)  # worked out again now, so copies that changed since the question are respected
            listed = await listed_copies(player)
            for row, times in plan:
                rows = ClubOwnership.objects.filter(player=player, club_id=row.club_id, club__enabled=True)
                if tier == "prismatic":
                    changed = await rows.filter(shiny_count__gte=PRISMATIC_COST * times + listed.get((row.club_id, "shiny"), 0)).aupdate(
                        count=F("count") - (PRISMATIC_COST - 1) * times,
                        shiny_count=F("shiny_count") - PRISMATIC_COST * times,
                        prismatic_count=F("prismatic_count") + times,
                    )
                else:
                    changed = await rows.filter(
                        count__gte=F("shiny_count") + F("prismatic_count") + F("cosmic_count") + F("eclipse_count") + F("supernova_count") + F("darkvoid_count")
                        + RANKUP_COST * times + listed.get((row.club_id, "normal"), 0)
                    ).aupdate(count=F("count") - (RANKUP_COST - 1) * times, shiny_count=F("shiny_count") + times)
                if changed:
                    done.append((row.club, times))
            if done:
                crafter = await Player.objects.aget(pk=player.pk)
                data = dict(crafter.extra_data or {})
                crafts = dict(data.get(CRAFTS_KEY) or {})
                for club, times in done:
                    crafts[str(club.id)] = int(crafts.get(str(club.id), 0) or 0) + times
                data[CRAFTS_KEY] = crafts
                crafter.extra_data = data
                await crafter.asave(update_fields=["extra_data"])
        if not done:
            await interaction.edit_original_response(content="You no longer have enough spare copies of any club.", view=None)
            return
        ranks = sum(times for _, times in done)
        cost = PRISMATIC_COST if tier == "prismatic" else RANKUP_COST
        # the result is public: the picture of the first club and the name of every club
        lines, used = [], 0
        for index, (club, times) in enumerate(done):
            line = f"{club_mark(club)}**{club.name}** x{times}"
            if used + len(line) + 1 > RANKUP_PUBLIC_LIMIT:
                lines.append(f"...and {len(done) - index} more")
                break
            lines.append(line)
            used += len(line) + 1
        embed = discord.Embed(
            title=f"{interaction.user.display_name} ranked up all! {TIER_EMOJI[tier]}",
            description=f"Made **{ranks}** {tier} club{'s' if ranks != 1 else ''} from **{len(done)}** club{'s' if len(done) != 1 else ''}, "
            f"using {ranks * cost} {'shiny' if tier == 'prismatic' else 'normal'} copies.\n" + "\n".join(lines),
            color=TIER_COLOR[tier],
        )
        file = None
        try:
            first = done[0][0]
            raw = await asyncio.to_thread(read_image, first)
            data = await asyncio.to_thread(tier_card, raw, first, tier)  # the first club on its shiny / prismatic card
            filename = card_filename(first, data, raw)
            embed.set_image(url=f"attachment://{filename}")
            embed.set_footer(text=f"Pictured: {first.name}")
            file = discord.File(io.BytesIO(data), filename=filename)
        except Exception:
            log.exception("Could not read the first rank up picture")
            embed.set_image(url=None)
        try:
            await interaction.followup.send(embed=embed, **({"file": file} if file is not None else {}))
            await interaction.edit_original_response(content="✅ Done! The result was posted in the channel.", embed=None, view=None)
        except discord.HTTPException:
            log.exception("Could not post the rank up result in the channel")
            await interaction.edit_original_response(content=None, embed=embed, view=None)
        if tier == "shiny":  # the shinies made by ranking up tick those clubs' shiny bingo tiles
            for club, _times in done:
                try:
                    await load_sibling("bingo").on_gain(player, club.id, "shiny", "rankup")
                except Exception:
                    log.exception("Could not tick bingo after a rank up")
        events = 0
        for club, times in done:
            for _ in range(times):
                if events >= 100:
                    break
                events += 1
                await fire_quest(self.user_id, {"kind": "rankup", "tier": tier, "xp": club_xp(bool(club.is_legacy), tier)}, interaction)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="Cancelled.", view=None)


async def quest_snapshot(user_id: int):
    """(this week's quests, reroll tokens). Creates the week's quests the first time they're needed."""
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        state, created = await current_quests(player)
        if created:
            await save_quests(player, state)
        tokens = get_inventory(player.extra_data).get("quest_reroll", 0)
    return state, tokens


async def daily_snapshot(user_id: int) -> dict:
    """Today's daily quests. Creates them the first time they're needed."""
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        state, created = await current_daily(player)
        if created:
            await save_daily(player, state)
    return state


async def roll_club_pack(player: Player):
    """Open a club pack of PACK_SIZE clubs for a player. Returns (lines, featured club, image bytes, coins refunded)."""
    rows = [row async for row in Club.objects.filter(enabled=True, is_secret=False).values_list("id", "is_legacy")]
    if not rows:
        raise ValueError("There are no clubs yet.")
    chosen_ids = pack_sample(rows, PACK_SIZE, await moon_ids())
    found = {club.id: club async for club in Club.objects.filter(id__in=chosen_ids)}
    clubs = [found[club_id] for club_id in chosen_ids]
    featured = next((club for club in clubs if club.is_legacy), clubs[0])
    data = await asyncio.to_thread(read_image, featured)

    lines = []
    duplicates = 0
    for club in clubs:
        star = f"{LEGACY_MARK} " if club.is_legacy else ""
        if await record_find(player, club, source="pack"):
            lines.append(f"{star}**{club.name}** (New)")
        else:
            duplicates += 1
            lines.append(f"{star}**{club.name}** (Duplicate)")
    refund = duplicates * DUPLICATE_REFUND
    if refund:
        await player.add_money(refund)
    return lines, featured, data, refund


async def roll_legacy_pack(player: Player):
    """Open a legacy pack (one random legacy club). Returns (club, image bytes, is_new)."""
    ids = [club_id async for club_id in Club.objects.filter(enabled=True, is_secret=False, is_legacy=True).values_list("id", flat=True)]
    if not ids:
        raise ValueError("There are no legacy clubs yet.")
    club = await Club.objects.aget(id=random.choice(ids))
    data = await asyncio.to_thread(read_image, club)
    is_new = await record_find(player, club, source="pack")
    return club, data, is_new


async def roll_shiny_pack(player: Player):
    """Open a shiny pack: one random club that is always shiny (it may be one you already have). Returns (club, image bytes, is_new)."""
    rows = [row async for row in Club.objects.filter(enabled=True, is_secret=False).values_list("id", "is_legacy")]
    if not rows:
        raise ValueError("There are no clubs yet.")
    club_id = pack_sample(rows, 1, await moon_ids())[0]
    club = await Club.objects.aget(id=club_id)
    data = await asyncio.to_thread(read_image, club)
    is_new = await record_find(player, club, "shiny", source="pack")
    return club, data, is_new


async def roll_cosmic_pack(player: Player):
    """Open a cosmic pack: one random club that is always cosmic (it may be one you already have). Returns (club, image bytes, is_new)."""
    rows = [row async for row in Club.objects.filter(enabled=True, is_secret=False).values_list("id", "is_legacy")]
    if not rows:
        raise ValueError("There are no clubs yet.")
    club_id = pack_sample(rows, 1, await moon_ids())[0]
    club = await Club.objects.aget(id=club_id)
    data = await asyncio.to_thread(read_image, club)
    is_new = await record_find(player, club, "cosmic", source="pack")
    return club, data, is_new


async def roll_prismatic_pack(player: Player):
    """Open a prismatic pack: one random club that is always prismatic (it may be one you already have). Returns (club, image bytes, is_new)."""
    rows = [row async for row in Club.objects.filter(enabled=True, is_secret=False).values_list("id", "is_legacy")]
    if not rows:
        raise ValueError("There are no clubs yet.")
    club_id = pack_sample(rows, 1, await moon_ids())[0]
    club = await Club.objects.aget(id=club_id)
    data = await asyncio.to_thread(read_image, club)
    is_new = await record_find(player, club, "prismatic", source="pack")
    return club, data, is_new


STORED_PACKS = ("club_pack", "legacy_pack", "shiny_pack", "prismatic_pack", "cosmic_pack")  # packs you can open from your inventory


async def take_stored_item(user_id: int, key: str):
    """Use up one stored item. Returns (player, True), or (player, False) when there was none."""
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        data = dict(player.extra_data or {})
        inventory = get_inventory(data)
        if not inventory.get(key):
            return player, False
        inventory[key] -= 1
        data[INVENTORY_KEY] = inventory
        player.extra_data = data
        await player.asave(update_fields=["extra_data"])
        return player, True


async def return_stored_item(user_id: int, key: str, amount: int = 1):
    """Put an item back (something went wrong) or add items to a player's inventory. Returns the player."""
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        data = dict(player.extra_data or {})
        inventory = get_inventory(data)
        inventory[key] = inventory.get(key, 0) + amount
        data[INVENTORY_KEY] = inventory
        player.extra_data = data
        await player.asave(update_fields=["extra_data"])
        return player


async def open_stored_pack(player: Player, key: str):
    """Open one pack the player already took out of their inventory. Returns (embed, file)."""
    if key == "club_pack":
        lines, featured, data_bytes, refund = await roll_club_pack(player)
        footer = "From your inventory"
        if refund:
            footer += f" • Refunded {refund} for duplicates"
        return pack_embed("Club Pack opened!", lines, featured, data_bytes, footer)
    if key == "shiny_pack":
        club, data_bytes, is_new = await roll_shiny_pack(player)
        title, mark = "Shiny Pack opened!", TIER_EMOJI["shiny"]
    elif key == "prismatic_pack":
        club, data_bytes, is_new = await roll_prismatic_pack(player)
        title, mark = "Prismatic Pack opened!", TIER_EMOJI["prismatic"]
    elif key == "cosmic_pack":
        club, data_bytes, is_new = await roll_cosmic_pack(player)
        title, mark = "Cosmic Pack opened!", TIER_EMOJI["cosmic"]
    else:
        club, data_bytes, is_new = await roll_legacy_pack(player)
        title, mark = "Legacy Pack opened!", LEGACY_MARK
    card = tier_card(data_bytes, club, {"shiny_pack": "shiny", "prismatic_pack": "prismatic", "cosmic_pack": "cosmic"}.get(key, "normal"))
    filename = card_filename(club, card, data_bytes)
    embed = discord.Embed(title=title, description=f"{mark} **{club.name}** {'(New)' if is_new else '(Duplicate)'}")
    embed.set_image(url=f"attachment://{filename}")
    embed.set_footer(text="From your inventory")
    return embed, discord.File(io.BytesIO(card), filename=filename)


def get_spotlight_bought(extra_data) -> dict[int, int]:
    """{club id: copies of that spotlight club the player has bought}."""
    raw = (extra_data or {}).get(SPOTLIGHT_KEY)
    bought: dict[int, int] = {}
    if isinstance(raw, dict):
        for key, value in raw.items():
            try:
                bought[int(key)] = int(value)
            except (TypeError, ValueError):
                continue
    return bought


async def load_spotlights() -> list:
    """The spotlight clubs for sale right now, in the order set in the admin panel."""
    rows = SpotlightClub.objects.select_related("club").filter(enabled=True, club__enabled=True, club__is_secret=False).order_by("position", "id")
    return [spot async for spot in rows][:SPOTLIGHT_MAX]


SHOP_CACHE_SECONDS = 60  # how long changes made in the admin panel can take to show up in /club shop
_shop_cache: dict = {"at": None, "rows": {}}


async def load_shop_rows() -> dict[str, dict]:
    """The "Shop items" rows from the admin panel, by item key (kept for a minute). A problem here never breaks the shop."""
    now = time.monotonic()
    if _shop_cache["at"] is not None and now - _shop_cache["at"] < SHOP_CACHE_SECONDS:
        return _shop_cache["rows"]
    try:
        rows = {}
        async for entry in ShopItem.objects.all():
            rows[entry.key] = {
                "enabled": bool(entry.enabled),
                "price": entry.price,
                "position": entry.position,
                "limit": entry.limit,
                "sale_price": entry.sale_price,
                "sale_ends": entry.sale_ends,
                "name": (entry.name or "").strip(),
                "description": (entry.description or "").strip(),
            }
    except Exception:
        log.exception("Could not load the shop item settings")
        rows = _shop_cache["rows"]
    _shop_cache["at"] = now
    _shop_cache["rows"] = rows
    return rows


def shop_limit(key: str, default: int) -> int:
    """A weekly limit that the admin panel may have changed (read from what was loaded last)."""
    row = _shop_cache["rows"].get(key)
    if row and row.get("limit") is not None:
        return int(row["limit"])
    return default


def fragment_limit() -> int:
    return shop_limit("family_fragment", FRAGMENT_SHOP_LIMIT)


def reroll_limit() -> int:
    return shop_limit("quest_reroll", QUEST_REROLL_LIMIT)


def build_shop_catalog(rows: dict, now: datetime | None = None, shop: str = "club") -> dict[str, dict]:
    """SHOP_ITEMS with the admin panel's changes applied: hidden items left out, new prices, sales, names and order.
    `shop` is "club" (/club shop) or "derby" (/derbyclash shop): each item is sold in one of them."""
    now = now or timezone.now()
    entries = []
    for index, (key, base) in enumerate(SHOP_ITEMS.items()):
        if base.get("noshop"):  # stored tickets are never sold
            continue
        if base.get("shop", "club") != shop:
            continue
        item = dict(base)
        position = (index + 1) * 10
        row = rows.get(key)
        if row and not item.get("unavailable"):
            if not row.get("enabled", True):
                continue
            if row.get("price") is not None:
                item["price"] = int(row["price"])
            if row.get("position") is not None:
                position = int(row["position"])
            if row.get("name"):
                item["name"] = row["name"]
            limit = row.get("limit")
            if limit is not None and key in RC_SHOP_KEYS.values():
                default = RC_SHOP_LIMITS["normal" if key == "redcard_run" else "extreme"]
                item["info"] = item["info"].replace(f"max {default} a day", f"max {int(limit)} a day")
                item["limit_day"] = int(limit)
            if limit is not None and key in PACK_SPECS:
                item["info"] = item["info"].replace(f"max {PACK_SPECS[key][1]} a day", f"max {int(limit)} a day")
            if limit is not None and key in ("family_fragment", "quest_reroll"):
                default = FRAGMENT_SHOP_LIMIT if key == "family_fragment" else QUEST_REROLL_LIMIT
                item["info"] = item["info"].replace(f"max {default} a week", f"max {int(limit)} a week")
                if key == "family_fragment":
                    item["limit_week"] = int(limit)
            if row.get("description"):
                item["info"] = row["description"]
            sale, ends = row.get("sale_price"), row.get("sale_ends")
            if sale is not None and (ends is None or ends > now):
                item["list_price"] = item["price"]
                item["price"] = int(sale)
                item["sale_ends"] = ends
        entries.append((position, index, key, item))
    entries.sort(key=lambda entry: entry[:2])
    return {key: item for _position, _index, key, item in entries}


async def load_shop_catalog(shop: str = "club") -> dict[str, dict]:
    return build_shop_catalog(await load_shop_rows(), shop=shop)


def shop_price_text(item: dict) -> str:
    """The price in the shop list: a sale shows the old price crossed out."""
    if item.get("list_price") is not None:
        ends = item.get("sale_ends")
        until = f" until <t:{int(ends.timestamp())}:R>" if ends is not None else ""
        return f"~~{item['list_price']}~~ **{item['price']}** {settings.currency_name} 🏷️ SALE{until}"
    return f"{item['price']} {settings.currency_name}"


class ShopView(discord.ui.View):
    """/club shop: buy packs and tokens (in bulk if you like) and open the packs you have stored, one at a time."""

    shop = "club"  # which shop this is (the Derby shop is a subclass)
    bulk = SHOP_BULK

    def __init__(self, user_id: int, money: int, extra_data, spotlights=None, catalog=None):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.money = money
        self.inventory = get_inventory(extra_data)
        self.fragment_left = fragment_shop_left(extra_data)
        self.spot_bought = get_spotlight_bought(extra_data)
        self.boost_until = xp_boost_end(extra_data)
        self.selected = "club_pack"
        self.origin: discord.Interaction | None = None
        self.items = dict(catalog if catalog is not None else {k: v for k, v in SHOP_ITEMS.items() if not v.get("noshop") and v.get("shop", "club") == self.shop})
        self.derby = self.derby_data(extra_data)  # the buy limits and what you already unlocked in Derby Clash (only the Derby shop needs it)
        self.run_left = {mode: rc_buys_left(extra_data, mode) for mode in RC_SHOP_KEYS}
        self.pack_left = {k: pack_buys_left(extra_data, k) for k in PACK_SPECS}
        self.daily_left = self.read_daily_left(extra_data)
        self.caps: dict = {}  # attack chests / shard boxes worth holding (filled in by /club shop)
        if self.selected not in self.items:
            self.selected = next(iter(self.items), "club_pack")
        for spot in (spotlights or [])[:SPOTLIGHT_MAX]:
            self.items[f"spot:{spot.pk}"] = {
                "name": spot.club.name,
                "emoji": "🌟",
                "price": spot.price,
                "info": f"Spotlight club (max {SPOTLIGHT_LIMIT} copies)",
                "spotlight": spot,
            }
        self.item_select.options = [
            discord.SelectOption(
                label=(f"{item['name']} (Club pass only)" if item.get("unavailable") else f"{item['name']} ({item['price']} {settings.currency_name}{', sale' if item.get('list_price') is not None else ''})")[:100],
                value=key,
                emoji=item["emoji"],
                description=item["info"][:100],
            )
            for key, item in self.items.items()
        ]
        self.buy_buttons = []
        for qty in self.bulk:
            button = discord.ui.Button(label=f"Buy x{qty}", style=discord.ButtonStyle.success, row=1)
            button.callback = self.make_buy_callback(qty)
            self.buy_buttons.append(button)
            self.add_item(button)
        self.sync()

    def make_buy_callback(self, qty: int):
        async def callback(interaction: discord.Interaction):
            await self.buy(interaction, qty)

        return callback

    def sync(self):
        item = self.items[self.selected]
        for option in self.item_select.options:
            option.default = option.value == self.selected
        owned = bool(item.get("once")) and bool(self.inventory.get(self.selected))
        for button, qty in zip(self.buy_buttons, self.bulk):
            button.label = f"Buy x{qty} ({item['price'] * qty})"
            button.disabled = self.money < item["price"] * qty
            if item.get("unavailable"):  # can't be bought (for example the Spotlight Club Token)
                button.disabled = True
                button.label = "Club pass only" if qty == 1 else f"Buy x{qty}"
            elif item.get("pack"):  # the Small Energy Pack: used the moment it is bought, one at a time, a few a day
                left = self.pack_left.get(self.selected, 0)
                button.disabled = qty != 1 or left <= 0 or self.money < item["price"]
                button.label = ("Sold out today" if left <= 0 else f"Buy ({item['price']})") if qty == 1 else f"Buy x{qty}"
            elif item.get("refill"):  # the Season Energy Refill: used the moment it is bought, one at a time, a few a day
                left = self.pack_left.get(self.selected, 0)
                button.disabled = qty != 1 or left <= 0 or self.money < item["price"]
                button.label = ("Sold out today" if left <= 0 else f"Refill ({item['price']})") if qty == 1 else f"Buy x{qty}"
            elif item.get("instant"):  # used the moment it is bought (the XP Boost): one at a time, not while one runs
                active = self.boost_until is not None and self.boost_until > timezone.now()
                button.disabled = qty != 1 or active or self.money < item["price"]
                button.label = ("⚡ Boost active" if active else f"Buy ({item['price']})") if qty == 1 else f"Buy x{qty}"
            elif item.get("spotlight"):  # a few copies per club
                left = SPOTLIGHT_LIMIT - self.spot_bought.get(item["spotlight"].club_id, 0)
                button.disabled = qty > left or self.money < item["price"] * qty
                if left <= 0:
                    button.label = f"✅ Maxed ({SPOTLIGHT_LIMIT}/{SPOTLIGHT_LIMIT})" if qty == 1 else f"Buy x{qty}"
            elif item.get("hold_max"):  # one at a time, and only while you don't already hold one
                have = self.inventory.get(self.selected, 0) >= item["hold_max"] or self.derby_owned(self.selected, item)
                button.disabled = qty != 1 or have or self.money < item["price"]
                button.label = ("✅ You have one" if have else f"Buy ({item['price']})") if qty == 1 else f"Buy x{qty}"
            elif item.get("run_mode"):  # a Red Card Run: starts at once, one at a time, a few a day, never while one is open
                left = self.run_left.get(item["run_mode"], 0)
                busy = self.user_id in RC_ACTIVE
                button.disabled = qty != 1 or left <= 0 or busy or self.money < item["price"]
                button.label = ("Sold out today" if left <= 0 else "Run in progress" if busy else f"Buy ({item['price']})") if qty == 1 else f"Buy x{qty}"
            elif item.get("daily_limit"):  # one at a time, and only a few every day
                left = self.daily_left.get(self.selected, 0)
                button.disabled = qty != 1 or left <= 0 or self.money < item["price"]
                button.label = ("Sold out today" if left <= 0 else f"Buy ({item['price']})") if qty == 1 else f"Buy x{qty}"
            elif item.get("limit_week"):  # one at a time, and only a few every week
                left = self.fragment_left
                button.disabled = qty != 1 or left <= 0 or self.money < item["price"]
                button.label = ("Sold out this week" if left <= 0 else f"Buy ({item['price']})") if qty == 1 else f"Buy x{qty}"
            elif item.get("buy_limit"):  # a few can be bought, ever (tokens)
                left = max(0, item["buy_limit"] - self.derby["bought"].get(self.selected, 0))
                button.disabled = qty > left or self.money < item["price"] * qty
                if left <= 0:
                    button.label = f"✅ Maxed ({item['buy_limit']}/{item['buy_limit']})" if qty == 1 else f"Buy x{qty}"
            elif item.get("derby_cap"):  # chests and boxes: only as many as there are attacks / shards left to find
                left = max(0, self.caps.get(self.selected, 0) - self.inventory.get(self.selected, 0))
                button.disabled = qty > left or self.money < item["price"] * qty
                if left <= 0 and qty == 1:
                    button.label = "Nothing left to find"
            elif item.get("once"):  # something you can only have once: a single Buy button
                button.disabled = owned or qty != 1 or self.money < item["price"]
                button.label = "✅ Owned" if owned else (f"Buy ({item['price']})" if qty == 1 else f"Buy x{qty}")
        club_packs = self.inventory.get("club_pack", 0)
        legacy_packs = self.inventory.get("legacy_pack", 0)
        shiny_packs = self.inventory.get("shiny_pack", 0)
        prismatic_packs = self.inventory.get("prismatic_pack", 0)
        cosmic_packs = self.inventory.get("cosmic_pack", 0)
        self.open_cosmic.label = f"Open a cosmic pack ({cosmic_packs})"
        self.open_cosmic.disabled = cosmic_packs <= 0
        self.open_prismatic.label = f"Open a prismatic pack ({prismatic_packs})"
        self.open_prismatic.disabled = prismatic_packs <= 0
        self.open_club.label = f"Open a club pack ({club_packs})"
        self.open_club.disabled = club_packs <= 0
        self.open_legacy.label = f"Open a legacy pack ({legacy_packs})"
        self.open_legacy.disabled = legacy_packs <= 0
        self.open_shiny.label = f"Open a shiny pack ({shiny_packs})"
        self.open_shiny.disabled = shiny_packs <= 0
        tokens = self.inventory.get("spotlight_token", 0)
        self.use_token.label = f"Use spotlight token ({tokens})"
        self.use_token.disabled = tokens <= 0 or not item.get("spotlight")

    title = "Club shop"
    footer = "Packs you buy here are stored and opened one at a time."

    def read_daily_left(self, extra_data) -> dict:
        """How many of each once-a-day item (the Cooldown Token) can still be bought today."""
        cooldowns = load_sibling("cooldowns")
        return {k: cooldowns.daily_left(extra_data, k, v["daily_limit"]) for k, v in self.items.items() if v.get("daily_limit")}

    def derby_data(self, extra_data) -> dict:
        if self.shop == "derby":
            return load_sibling("derby").get_derby(extra_data)
        try:
            return {"bought": dict(load_sibling("derby").get_derby(extra_data)["bought"]), "charm_slots": 1}  # the Income Token's buy limit lives here too
        except Exception:
            log.exception("Could not read the buy limits")
            return {"bought": {}, "charm_slots": 1}

    def derby_owned(self, key: str, item: dict) -> bool:
        """The extra charm slot is already unlocked (it lives in your Derby Clash data, not in your inventory)."""
        return bool(item.get("derby_once")) and key == "charm_slot" and self.derby["charm_slots"] >= 2

    def make_embed(self) -> discord.Embed:
        lines = []
        spotlight_lines = []
        last_group = None
        for key, item in self.items.items():
            pointer = "▶ " if key == self.selected else ""
            if item.get("group") and item["group"] != last_group:  # the Derby shop is split in groups
                last_group = item["group"]
                lines.append(f"**━━ {last_group} ━━**")
            if item.get("spotlight"):
                bought = self.spot_bought.get(item["spotlight"].club_id, 0)
                spotlight_lines.append(
                    f"{pointer}🌟 **{item['name']}**: {item['price']} {settings.currency_name} ({bought}/{SPOTLIGHT_LIMIT} bought)"
                )
                continue
            owned = " ✅ **Owned**" if item.get("once") and self.inventory.get(key) else ""
            if self.derby_owned(key, item):
                owned = " ✅ **Unlocked**"
            if item.get("unavailable"):
                have = self.inventory.get(key, 0)
                lines.append(f"{pointer}{item['emoji']} **{item['name']}**: Only available in the club pass" + (f" (you have {have})" if have else "") + f"\n{item['info']}")
                continue
            if item.get("instant") and self.boost_until is not None and self.boost_until > timezone.now():
                owned = f" ⚡ **Active** until <t:{int(self.boost_until.timestamp())}:R>"
            if item.get("hold_max") and self.inventory.get(key, 0) >= item["hold_max"]:
                owned = " ✅ **You have one**"
            if item.get("limit_week"):
                owned = f" ({self.fragment_left}/{item['limit_week']} left this week)"
            if item.get("daily_limit"):
                owned = f" ({self.daily_left.get(key, 0)}/{item['daily_limit']} left today)"
            if item.get("limit_day"):
                owned = f" ({self.run_left.get(item['run_mode'], 0)}/{item['limit_day']} left today)"
            if item.get("pack") or item.get("refill"):
                owned = f" ({self.pack_left.get(key, 0)}/{shop_limit(key, PACK_SPECS.get(key, (0, ENERGY_PACK_DAILY))[1])} left today)"
            if item.get("buy_limit"):
                owned = f" ({self.derby['bought'].get(key, 0)}/{item['buy_limit']} bought)"
            line = f"{pointer}{item['emoji']} **{item['name']}**: {shop_price_text(item)}{owned}\n{item['info']}"
            if key == self.selected and item.get("details"):
                line += "\n" + "\n".join(f"• {detail}" for detail in item["details"])
            lines.append(line)
        text = "\n\n".join(lines)
        if self.shop != "club":  # a heading sits right above its first item
            for item in {i["group"] for i in self.items.values() if i.get("group")}:
                text = text.replace(f"**━━ {item} ━━**\n\n", f"**━━ {item} ━━**\n")
        if spotlight_lines:
            text += f"\n\n🌟 **SPOTLIGHT CLUBS** 🌟\nLimited picks, max {SPOTLIGHT_LIMIT} copies each.\n" + "\n".join(spotlight_lines)
        text += f"\n\n💰 Balance: **{self.money} {settings.currency_name}**"
        embed = discord.Embed(title=self.title, description=text, color=GOLD)
        embed.set_footer(text=self.footer)
        return embed

    async def payload(self) -> dict:
        """What to show: the shop embed, this view, and (for a spotlight club) its logo."""
        embed = self.make_embed()
        files = []
        spot = self.items[self.selected].get("spotlight")
        if spot is not None:
            try:
                data = await asyncio.to_thread(read_image, spot.club)
                filename = "spotlight" + (os.path.splitext(spot.club.image.name)[1] or ".png")
                embed.set_thumbnail(url=f"attachment://{filename}")
                files.append(discord.File(io.BytesIO(data), filename=filename))
            except Exception:
                log.exception("Could not load the spotlight club picture")
        return {"embed": embed, "view": self, "attachments": files}

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your shop. Run the command yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.origin is not None:
            try:
                await self.origin.edit_original_response(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.select(placeholder="Choose an item", options=[discord.SelectOption(label="-", value="club_pack")], row=0)
    async def item_select(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.selected = select.values[0]
        self.sync()
        await interaction.response.edit_message(**await self.payload())

    async def buy_spotlight(self, interaction: discord.Interaction, qty: int):
        """A spotlight club: the club goes straight into your collection. Max SPOTLIGHT_LIMIT copies of each."""
        key = self.selected
        spot = self.items[key]["spotlight"]
        error = None
        club = None
        data = None
        results: list[bool] = []
        cost = 0
        async with user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            fresh = await SpotlightClub.objects.select_related("club").filter(
                pk=spot.pk, enabled=True, club__enabled=True
            ).afirst()
            bought = get_spotlight_bought(player.extra_data)
            left = SPOTLIGHT_LIMIT - bought.get(spot.club_id, 0)
            if fresh is None:
                error = "That club isn't in the spotlight any more."
            elif qty > left:
                error = f"You can only buy {SPOTLIGHT_LIMIT} copies of each spotlight club."
            else:
                cost = fresh.price * qty
                try:
                    await player.remove_money(cost)
                except ValueError:
                    error = f"That costs {cost} {settings.currency_name}, and you have {player.money}."
                else:
                    try:
                        club = fresh.club
                        data = await asyncio.to_thread(read_image, club)
                        for _ in range(qty):
                            results.append(await record_find(player, club, source="shop"))
                        bought[club.id] = bought.get(club.id, 0) + qty
                        extra = dict(player.extra_data or {})
                        extra[SPOTLIGHT_KEY] = {str(club_id): amount for club_id, amount in bought.items()}
                        player.extra_data = extra
                        await player.asave(update_fields=["extra_data"])
                    except Exception:
                        log.exception("Could not buy a spotlight club")
                        await player.add_money(cost)
                        club = None
                        error = "Something went wrong, so you were refunded."
            self.money = player.money
            self.inventory = get_inventory(player.extra_data)
            self.spot_bought = get_spotlight_bought(player.extra_data)
            if fresh is not None:  # the price may have been changed in the admin panel
                self.items[key]["price"] = fresh.price
        self.sync()
        await interaction.response.edit_message(**await self.payload())
        if error:
            await interaction.followup.send(error, ephemeral=True)
            return
        status = "(New)" if results[0] else "(Duplicate)"
        embed = discord.Embed(
            title="🌟 Spotlight club bought!",
            description=f"{interaction.user.mention} bought **{club.name}** {status}" + (f" x{qty}" if qty > 1 else ""),
            color=GOLD,
        )
        filename = "club" + (os.path.splitext(club.image.name)[1] or ".png")
        embed.set_image(url=f"attachment://{filename}")
        embed.set_footer(text=f"Spent {cost} {settings.currency_name} • {self.spot_bought.get(club.id, 0)}/{SPOTLIGHT_LIMIT} bought")
        await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(data), filename=filename))
        await fire_quest(self.user_id, {"kind": "shop_spend", "amount": cost}, interaction)
        await fire_quest(self.user_id, {"kind": "spotlight"}, interaction)

    async def buy_refill(self, interaction: discord.Interaction, qty: int):
        """The Season Energy Refill: fills the Season energy to the max the moment it is bought. Nothing is stored and nothing is charged if it is already full."""
        cost = self.items["energy_refill"]["price"]
        season_file = load_sibling("season")
        s = await season_file.load_settings()
        error = None
        text = None
        async with user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            data = season_file.get_season(player.extra_data)
            value, _wait = season_file.energy_state(data, s)
            cap = max(1, int(s["energy_max"]))
            limit = shop_limit("energy_refill", ENERGY_REFILL_DAILY)
            if qty != 1:
                error = "You can only buy one Energy Refill at a time."
            elif value >= cap:
                error = f"Your Season energy is already full ({value}/{cap}). You weren't charged."
            elif pack_buys_today(player.extra_data, "energy_refill") >= limit:
                error = f"You've already bought your Season Energy Refill{'s' if limit != 1 else ''} for today ({limit} a day). You can buy more after UK midnight."
            else:
                try:
                    await player.remove_money(cost)
                except ValueError:
                    error = f"That costs {cost} {settings.currency_name}, and you have {player.money}."
                else:
                    try:
                        data["energy"] = {"value": None, "stamp": None}  # None = full
                        extra = dict(player.extra_data or {})
                        extra[season_file.SEASON_KEY] = data
                        extra[ENERGY_REFILL_KEY] = {"day": uk_today(), "n": pack_buys_today(player.extra_data, "energy_refill") + 1}
                        player.extra_data = extra
                        await player.asave(update_fields=["extra_data"])
                        text = f"⚡ Your Season energy is full: {cap}/{cap} (it was {value}/{cap})."
                    except Exception:
                        log.exception("Could not refill the Season energy")
                        await player.add_money(cost)
                        error = "Something went wrong, so you were refunded."
            self.money = player.money
            self.inventory = get_inventory(player.extra_data)
            self.pack_left = {k: pack_buys_left(player.extra_data, k) for k in PACK_SPECS}
        self.sync()
        await interaction.response.edit_message(**await self.payload())
        if error:
            await interaction.followup.send(error, ephemeral=True)
            return
        await interaction.followup.send(f"{text}\nSpent {cost} {settings.currency_name}.", ephemeral=True)
        await fire_quest(self.user_id, {"kind": "shop_spend", "amount": cost}, interaction)

    async def buy_pack(self, interaction: discord.Interaction, qty: int, key: str = "energy_pack"):
        """The Small and Big Energy Packs: add Season energy the moment they are bought (never above the max). A few a day; nothing is
        charged if the energy is already full. Energy over the max is wasted, so the Big pack asks first when that would happen."""
        amount, _daily, _store = PACK_SPECS[key]
        if key == "big_energy_pack" and qty == 1:
            season_file = load_sibling("season")
            s = await season_file.load_settings()
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            value, _wait = season_file.energy_state(season_file.get_season(player.extra_data), s)
            cap = max(1, int(s["energy_max"]))
            if value < cap and value + amount > cap and pack_buys_left(player.extra_data, key) > 0:
                lost = value + amount - cap

                async def do_it(i2: discord.Interaction):
                    error, text, cost = await self.pack_purchase(key, qty, confirmed=True)
                    if self.origin is not None:
                        try:
                            self.sync()
                            await self.origin.edit_original_response(**await self.payload())
                        except discord.HTTPException:
                            log.warning("Could not refresh the shop after a pack", exc_info=True)
                    await i2.edit_original_response(content=error or f"{text}\nSpent {cost} {settings.currency_name}.", view=None)
                    if not error:
                        await fire_quest(self.user_id, {"kind": "shop_spend", "amount": cost}, i2)

                await interaction.response.send_message(
                    f"You have {value}/{cap} energy, so **{lost}** of the {amount} energy would be wasted. Buy it anyway for {self.items[key]['price']} {settings.currency_name}?",
                    view=AuctionConfirmView(self.user_id, do_it, "Buy anyway"),
                    ephemeral=True,
                )
                return
        error, text, cost = await self.pack_purchase(key, qty)
        self.sync()
        await interaction.response.edit_message(**await self.payload())
        if error:
            await interaction.followup.send(error, ephemeral=True)
            return
        await interaction.followup.send(f"{text}\nSpent {cost} {settings.currency_name}.", ephemeral=True)
        await fire_quest(self.user_id, {"kind": "shop_spend", "amount": cost}, interaction)

    async def pack_purchase(self, key: str, qty: int, confirmed: bool = False):
        """Charge for an energy pack and add the energy. Returns (error text or None, success text, price)."""
        item = self.items[key]
        cost = item["price"]
        amount, _daily, store = PACK_SPECS[key]
        name = item["name"]
        season_file = load_sibling("season")
        s = await season_file.load_settings()
        error = None
        text = None
        async with user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            data = season_file.get_season(player.extra_data)
            value, _wait = season_file.energy_state(data, s)
            cap = max(1, int(s["energy_max"]))
            limit = shop_limit(key, PACK_SPECS[key][1])
            if qty != 1:
                error = f"You can only buy one {name} at a time."
            elif value >= cap:
                error = f"Your Season energy is already full ({value}/{cap}). You weren't charged."
            elif pack_buys_today(player.extra_data, key) >= limit:
                error = f"You've already bought all {limit} {name}{'s' if limit != 1 else ''} for today. You can buy more after UK midnight."
            else:
                try:
                    await player.remove_money(cost)
                except ValueError:
                    error = f"That costs {cost} {settings.currency_name}, and you have {player.money}."
                else:
                    try:
                        season_file.give_energy(data, s, amount)
                        extra = dict(player.extra_data or {})
                        extra[season_file.SEASON_KEY] = data
                        extra[store] = {"day": uk_today(), "n": pack_buys_today(player.extra_data, key) + 1}
                        player.extra_data = extra
                        await player.asave(update_fields=["extra_data"])
                        now_value, _wait = season_file.energy_state(data, s)
                        text = f"{item['emoji']} +{now_value - value} Season energy: {now_value}/{cap} (it was {value}/{cap})."
                    except Exception:
                        log.exception("Could not add Season energy")
                        await player.add_money(cost)
                        error = "Something went wrong, so you were refunded."
            self.money = player.money
            self.inventory = get_inventory(player.extra_data)
            self.pack_left = {k: pack_buys_left(player.extra_data, k) for k in PACK_SPECS}
        return error, text, cost

    async def buy_boost(self, interaction: discord.Interaction, qty: int):
        """The XP Boost: starts the moment it is bought and doubles club pass XP for XP_BOOST_HOURS hours."""
        cost = self.items["xp_boost"]["price"]
        error = None
        end = None
        async with user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            running = xp_boost_end(player.extra_data)
            if qty != 1:
                error = "You can only buy one XP Boost at a time."
            elif running is not None:
                error = f"Your XP Boost is already running. It ends <t:{int(running.timestamp())}:R>."
            elif await active_pass() is None:
                error = "There's no club pass right now, so a boost would be wasted. You weren't charged."
            else:
                try:
                    await player.remove_money(cost)
                except ValueError:
                    error = f"That costs {cost} {settings.currency_name}, and you have {player.money}."
                else:
                    try:
                        end = timezone.now() + timedelta(hours=XP_BOOST_HOURS)
                        data = dict(player.extra_data or {})
                        data[XP_BOOST_KEY] = end.isoformat()
                        player.extra_data = data
                        await player.asave(update_fields=["extra_data"])
                    except Exception:
                        log.exception("Could not start an XP Boost")
                        await player.add_money(cost)
                        end = None
                        error = "Something went wrong, so you were refunded."
            self.money = player.money
            self.inventory = get_inventory(player.extra_data)
            self.boost_until = xp_boost_end(player.extra_data)
        self.sync()
        await interaction.response.edit_message(**await self.payload())
        if error:
            await interaction.followup.send(error, ephemeral=True)
            return
        embed = discord.Embed(
            title="⚡ XP Boost activated!",
            description=f"{interaction.user.mention} doubled their club pass XP until <t:{int(end.timestamp())}:R>!",
            color=GOLD,
        )
        embed.set_footer(text=f"Spent {cost} {settings.currency_name}")
        await interaction.followup.send(embed=embed)
        await fire_quest(self.user_id, {"kind": "shop_spend", "amount": cost}, interaction)

    async def redeem_token(self, interaction: discord.Interaction):
        """Use a Spotlight Club Token: a free copy of the selected spotlight club. It ignores the buying limit."""
        spot = self.items[self.selected].get("spotlight")
        if spot is None:
            await interaction.response.send_message("Pick a spotlight club in the menu first.", ephemeral=True)
            return
        error = None
        club = None
        data = None
        is_new = False
        async with user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            fresh = await SpotlightClub.objects.select_related("club").filter(
                pk=spot.pk, enabled=True, club__enabled=True
            ).afirst()
            inventory = get_inventory(player.extra_data)
            if fresh is None:
                error = "That club isn't in the spotlight any more."
            elif not inventory.get("spotlight_token"):
                error = "You don't have a Spotlight Club Token."
            else:
                try:
                    club = fresh.club
                    data = await asyncio.to_thread(read_image, club)
                    is_new = await record_find(player, club, source="spotlight token")
                    inventory["spotlight_token"] -= 1
                    extra = dict(player.extra_data or {})
                    extra[INVENTORY_KEY] = inventory
                    player.extra_data = extra
                    await player.asave(update_fields=["extra_data"])
                except Exception:
                    log.exception("Could not use a spotlight token")
                    club = None
                    error = "Something went wrong, so your token wasn't used."
            self.money = player.money
            self.inventory = get_inventory(player.extra_data)
        self.sync()
        await interaction.response.edit_message(**await self.payload())
        if error:
            await interaction.followup.send(error, ephemeral=True)
            return
        embed = discord.Embed(
            title="🌟 Spotlight token used!",
            description=f"{interaction.user.mention} got **{club.name}** {'(New)' if is_new else '(Duplicate)'}",
            color=GOLD,
        )
        filename = "club" + (os.path.splitext(club.image.name)[1] or ".png")
        embed.set_image(url=f"attachment://{filename}")
        embed.set_footer(text="From a Spotlight Club Token - it doesn't use up your buying limit")
        await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(data), filename=filename))
        await fire_quest(self.user_id, {"kind": "pack_open"}, interaction)  # so frames that need clubs are checked

    async def buy_run(self, interaction: discord.Interaction, qty: int):
        """A Red Card Run from the shop: the run starts at once (not stored), a few a day. It leaves the free cooldown alone."""
        key = self.selected
        item = self.items[key]
        mode = item["run_mode"]
        cost = item["price"]
        if qty != 1:
            await interaction.response.send_message(f"You can only buy one {item['name']} at a time.", ephemeral=True)
            return
        error, cfg, prizes = await rc_check(self.user_id, mode)  # nothing is charged if the run can't start
        if error:
            await interaction.response.send_message(error, ephemeral=True)
            return
        async with user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            if rc_buys_left(player.extra_data, mode) <= 0:
                error = f"You've already bought {rc_shop_limit(mode)} of these today. It resets at midnight UK time."
            else:
                try:
                    await player.remove_money(cost)
                except ValueError:
                    error = f"That costs {cost} {settings.currency_name}, and you have {player.money}."
                else:
                    try:
                        rc_set_buys(player, mode, 1)
                        await player.asave(update_fields=["extra_data"])
                    except Exception:
                        log.exception("Could not count a bought Red Card Run")
                        await player.add_money(cost)
                        error = "Something went wrong, so you were refunded."
            self.money = player.money
            self.inventory = get_inventory(player.extra_data)
            self.run_left = {m: rc_buys_left(player.extra_data, m) for m in RC_SHOP_KEYS}
        if error:
            RC_ACTIVE.discard(self.user_id)
            self.sync()
            await interaction.response.edit_message(**await self.payload())
            await interaction.followup.send(error, ephemeral=True)
            return
        self.sync()
        await interaction.response.edit_message(**await self.payload())
        ok = await rc_launch(
            interaction, mode, cfg, prizes, free=False, tell=False,
            intro=f"🟥 {interaction.user.mention} bought a **{item['name']}** for {cost} {settings.currency_name}!",
        )
        if not ok:  # give the money and the daily try back
            async with user_lock(self.user_id):
                player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
                await player.add_money(cost)
                rc_set_buys(player, mode, -1)
                await player.asave(update_fields=["extra_data"])
                self.money = player.money
                self.run_left = {m: rc_buys_left(player.extra_data, m) for m in RC_SHOP_KEYS}
            self.sync()
            try:
                await interaction.edit_original_response(**await self.payload())
            except discord.HTTPException:
                pass
            await interaction.followup.send("Something went wrong starting your run, so you were refunded.", ephemeral=True)
            return
        await fire_quest(self.user_id, {"kind": "shop_spend", "amount": cost}, interaction)

    async def buy_fragment(self, interaction: discord.Interaction, qty: int):
        """The League Fragment: gives a random new logo fragment right away, a few a week."""
        item = self.items["family_fragment"]
        cost = item["price"]
        error = None
        found = None
        async with user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            left = fragment_shop_left(player.extra_data)
            if qty != 1:
                error = "You can only buy one League Fragment at a time."
            elif left <= 0:
                error = f"You've already bought {fragment_limit()} League fragments this week. It resets on Monday."
            else:
                try:
                    await player.remove_money(cost)
                except ValueError:
                    error = f"That costs {cost} {settings.currency_name}, and you have {player.money}."
                else:
                    try:
                        raw = (player.extra_data or {}).get(QSTATS_KEY)
                        stats = dict(raw) if isinstance(raw, dict) else {}
                        found = await grant_fragment(player, stats)
                        if found is None:
                            await player.add_money(cost)
                            error = "There are no fragments left for you to get, so you were not charged."
                        else:
                            week, _reset = quest_week()
                            data = dict(player.extra_data or {})
                            data[QSTATS_KEY] = stats
                            data[FRAGMENT_SHOP_KEY] = {"week": week, "bought": fragment_limit() - left + 1}
                            player.extra_data = data
                            await player.asave(update_fields=["extra_data"])
                            if found["coins"]:
                                await player.add_money(found["coins"])
                    except Exception:
                        log.exception("Could not give a bought fragment")
                        await player.add_money(cost)
                        found = None
                        error = "Something went wrong, so you were refunded."
            self.money = player.money
            self.inventory = get_inventory(player.extra_data)
            self.fragment_left = fragment_shop_left(player.extra_data)
        self.sync()
        await interaction.response.edit_message(**await self.payload())
        if error:
            await interaction.followup.send(error, ephemeral=True)
            return
        await announce_fragment(found, self.user_id, interaction)
        await fire_quest(self.user_id, {"kind": "shop_spend", "amount": cost}, interaction)

    async def buy(self, interaction: discord.Interaction, qty: int):
        key = self.selected
        item = self.items[key]
        if not settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return
        if not item.get("spotlight") and not item.get("unavailable"):
            # the admin panel may have changed this item since the shop was opened
            fresh = (await load_shop_catalog(self.shop)).get(key)
            if fresh is None:
                await interaction.response.send_message(f"The {item['name']} isn't in the shop any more. Run the shop command again.", ephemeral=True)
                return
            if fresh["price"] != item["price"]:
                self.items[key] = fresh
                self.sync()
                await interaction.response.edit_message(**await self.payload())
                await interaction.followup.send(
                    f"The price of the {fresh['name']} just changed to **{fresh['price']} {settings.currency_name}**. Check it and press Buy again.",
                    ephemeral=True,
                )
                return
            self.items[key] = item = fresh
        cost = item["price"] * qty
        if item.get("unavailable"):
            await interaction.response.send_message(f"The {item['name']} is only available in the club pass.", ephemeral=True)
            return
        if item.get("spotlight"):
            await self.buy_spotlight(interaction, qty)
            return
        if item.get("run_mode"):
            await self.buy_run(interaction, qty)
            return
        if item.get("refill"):
            await self.buy_refill(interaction, qty)
            return
        if item.get("pack"):
            await self.buy_pack(interaction, qty, self.selected)
            return
        if item.get("instant"):
            await self.buy_boost(interaction, qty)
            return
        if item.get("limit_week"):
            await self.buy_fragment(interaction, qty)
            return
        error = None
        async with user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            if item.get("daily_limit") and (qty != 1 or load_sibling("cooldowns").daily_left(player.extra_data, key, item["daily_limit"]) <= 0):
                self.money = player.money
                self.daily_left = self.read_daily_left(player.extra_data)
                self.sync()
                await interaction.response.edit_message(**await self.payload())
                await interaction.followup.send(f"You've already bought today's {item['name']}. It resets at midnight UK time. You weren't charged.", ephemeral=True)
                return
            if item.get("hold_max") and (qty != 1 or get_inventory(player.extra_data).get(key, 0) >= item["hold_max"] or (item.get("derby_once") and load_sibling("derby").get_derby(player.extra_data)["charm_slots"] >= 2)):
                self.money = player.money
                self.inventory = get_inventory(player.extra_data)
                self.derby = self.derby_data(player.extra_data)
                self.sync()
                await interaction.response.edit_message(**await self.payload())
                await interaction.followup.send(
                    f"You already have the {item['name']}." if item.get("derby_once") else f"You already have a {item['name']}. It's used up when it saves a streak.",
                    ephemeral=True,
                )
                return
            if item.get("once") and (qty != 1 or get_inventory(player.extra_data).get(key)):
                self.money = player.money
                self.inventory = get_inventory(player.extra_data)
                self.derby = self.derby_data(player.extra_data)
                self.sync()
                await interaction.response.edit_message(**await self.payload())
                await interaction.followup.send(f"You already own the {item['name']}.", ephemeral=True)
                return
            if item.get("buy_limit"):
                bought = load_sibling("derby").get_derby(player.extra_data)["bought"].get(key, 0)
                if bought + qty > item["buy_limit"]:
                    self.money = player.money
                    self.derby = self.derby_data(player.extra_data)
                    self.sync()
                    await interaction.response.edit_message(**await self.payload())
                    await interaction.followup.send(f"You can only buy {item['buy_limit']} {item['name']}s in total ({bought} bought). You weren't charged.", ephemeral=True)
                    return
            if item.get("derby_cap"):
                self.caps = await derby_caps(player.extra_data)
                room = max(0, self.caps.get(key, 0) - get_inventory(player.extra_data).get(key, 0))
                if qty > room:
                    self.money = player.money
                    self.inventory = get_inventory(player.extra_data)
                    self.sync()
                    await interaction.response.edit_message(**await self.payload())
                    await interaction.followup.send(
                        f"There's only room for {room} more {item['name'].lower()}{'s' if room != 1 else ''} (one for everything you can still find). You weren't charged."
                        if room else f"There is nothing left for a {item['name'].lower()} to give. You weren't charged.",
                        ephemeral=True,
                    )
                    return
            try:
                await player.remove_money(cost)
            except ValueError:
                error = f"That costs {cost} {settings.currency_name}, and you have {player.money}."
            else:
                try:
                    data = dict(player.extra_data or {})
                    if item.get("daily_limit"):
                        data = load_sibling("cooldowns").with_daily_buy(data, key, qty)
                    inventory = get_inventory(data)
                    inventory[key] = inventory.get(key, 0) + qty
                    data[INVENTORY_KEY] = inventory
                    if item.get("buy_limit"):  # bought tokens count towards the limit (gifts don't)
                        derby_module = load_sibling("derby")
                        derby = derby_module.get_derby(data)
                        derby["bought"][key] = derby["bought"].get(key, 0) + qty
                        data[derby_module.DERBY_KEY] = derby
                    player.extra_data = data
                    await player.asave(update_fields=["extra_data"])
                except Exception:
                    log.exception("Could not store a shop purchase")
                    await player.add_money(cost)
                    error = "Something went wrong, so you were refunded."
            self.money = player.money
            self.inventory = get_inventory(player.extra_data)
            self.derby = self.derby_data(player.extra_data)
            self.daily_left = self.read_daily_left(player.extra_data)
            if item.get("derby_cap"):
                self.caps = await derby_caps(player.extra_data)
        if error:
            self.sync()
            await interaction.response.edit_message(**await self.payload())
            await interaction.followup.send(error, ephemeral=True)
            return
        self.sync()
        await interaction.response.edit_message(**await self.payload())
        await fire_quest(self.user_id, {"kind": "shop_spend", "amount": cost}, interaction)
        if key in STORED_PACKS:
            await fire_quest(self.user_id, {"kind": "buy_pack", "n": qty}, interaction)
        elif key in ("lottery_ticket", "gold_ticket"):
            await fire_quest(self.user_id, {"kind": "buy_ticket", "gold": key == "gold_ticket", "n": qty}, interaction)

    async def open_stored(self, interaction: discord.Interaction, key: str):
        player, found = await take_stored_item(self.user_id, key)
        self.inventory = get_inventory(player.extra_data)
        if not found:
            self.sync()
            await interaction.response.edit_message(**await self.payload())
            await interaction.followup.send("You don't have one of those to open.", ephemeral=True)
            return

        await interaction.response.defer()
        try:
            embed, file = await open_stored_pack(player, key)
        except Exception:
            log.exception("Could not open a stored pack")
            player = await return_stored_item(self.user_id, key)
            self.inventory = get_inventory(player.extra_data)
            self.sync()
            await interaction.edit_original_response(**await self.payload())
            await interaction.followup.send("Something went wrong opening that pack, so it's back in your inventory.", ephemeral=True)
            return

        self.money = player.money
        self.sync()
        await interaction.edit_original_response(**await self.payload())
        await interaction.followup.send(content=interaction.user.mention, embed=embed, file=file, ephemeral=False)
        await fire_quest(self.user_id, {"kind": "pack_open"}, interaction)

    @discord.ui.button(label="Open a club pack", emoji="📦", style=discord.ButtonStyle.primary, row=2)
    async def open_club(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.open_stored(interaction, "club_pack")

    @discord.ui.button(label="Open a legacy pack", emoji="⭐", style=discord.ButtonStyle.primary, row=2)
    async def open_legacy(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.open_stored(interaction, "legacy_pack")

    @discord.ui.button(label="Open a shiny pack", emoji="💎", style=discord.ButtonStyle.primary, row=2)
    async def open_shiny(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.open_stored(interaction, "shiny_pack")

    @discord.ui.button(label="Open a prismatic pack", emoji="🌈", style=discord.ButtonStyle.primary, row=2)
    async def open_prismatic(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.open_stored(interaction, "prismatic_pack")

    @discord.ui.button(label="Open a cosmic pack", emoji="🌌", style=discord.ButtonStyle.primary, row=3)
    async def open_cosmic(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.open_stored(interaction, "cosmic_pack")

    @discord.ui.button(label="Use spotlight token", emoji="🌟", style=discord.ButtonStyle.primary, row=2)
    async def use_token(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.redeem_token(interaction)


class DerbyShopView(ShopView):
    """/derbyclash shop: attacks, club upgrades, managers, Odyssey charms and arena skins. Same screen as the club shop, bulk x1 / x2 / x3."""

    shop = "derby"
    bulk = DERBY_SHOP_BULK
    title = "⚽ Derby Clash shop"
    footer = "What you buy is stored: open or use it from /club inventory."

    def __init__(self, user_id: int, money: int, extra_data, catalog=None):
        super().__init__(user_id, money, extra_data, None, catalog)
        for button in (self.open_club, self.open_legacy, self.open_shiny, self.open_prismatic, self.open_cosmic, self.use_token):
            self.remove_item(button)  # no packs or spotlight tokens in this shop


async def derby_shop_command(interaction: discord.Interaction):
    """/derbyclash shop (the Derby Clash file calls this)."""
    if not settings.currency_name:
        await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
        return
    player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
    catalog = await load_shop_catalog("derby")
    if not catalog:
        await interaction.response.send_message("The Derby Clash shop is empty right now.", ephemeral=True)
        return
    view = DerbyShopView(interaction.user.id, player.money, player.extra_data, catalog)
    view.caps = await derby_caps(player.extra_data)
    view.sync()
    await interaction.response.send_message(embed=view.make_embed(), view=view)
    view.origin = interaction


class RerollView(discord.ui.View):
    """The private menu where you pick which unfinished quest to swap."""

    def __init__(self, parent: "QuestView"):
        super().__init__(timeout=60)
        self.parent = parent
        options = [
            discord.SelectOption(
                label=quest_title(q)[:100],
                value=str(index),
                description=f"{q['tier'].title()} • {q['progress']}/{q['target']}",
                emoji=QUEST_TIER_EMOJI[q["tier"]],
            )
            for index, q in enumerate(parent.state["quests"])
            if q["progress"] < q["target"] and not q["claimed"]
        ]
        self.quest_select.options = options or [discord.SelectOption(label="Nothing to reroll", value="-1")]

    @discord.ui.select(placeholder="Which quest do you want to swap?", options=[discord.SelectOption(label="-", value="-1")])
    async def quest_select(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.stop()
        index = int(select.values[0])
        if index < 0:
            await interaction.response.edit_message(content="You don't have an unfinished quest to swap.", view=None)
            return
        text = await reroll_quest(self.parent.user_id, index)
        await interaction.response.edit_message(content=text, view=None)
        await self.parent.refresh()


class QuestView(discord.ui.View):
    """/quests weekly: this week's quests with a Claim button and a Reroll button."""

    def __init__(self, user_id: int, state: dict, tokens: int):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.state = state
        self.tokens = tokens
        self.message = None
        self.sync()

    def sync(self):
        quests = self.state["quests"]
        self.claim_button.disabled = not any(q["progress"] >= q["target"] and not q["claimed"] for q in quests)
        unfinished = any(q["progress"] < q["target"] and not q["claimed"] for q in quests)
        used = self.state.get("rerolls", 0)
        self.reroll_button.label = f"Reroll a quest ({self.tokens} token{'s' if self.tokens != 1 else ''})"
        self.reroll_button.disabled = self.tokens <= 0 or used >= reroll_limit() or not unfinished

    def make_embed(self) -> discord.Embed:
        _week, reset = quest_week()
        quests = self.state["quests"]
        blocks = []
        for q in quests:
            done = q["progress"] >= q["target"]
            reward = QUEST_REWARDS.get(q["tier"], 0)
            line = f"{quest_bar(q['progress'], q['target'])} {q['progress']}/{q['target']} • {coins_text(reward)}"
            if q["claimed"]:
                line += " • ✅ Claimed"
            elif done:
                line += " • 🎁 Ready to claim!"
            blocks.append(f"{QUEST_TIER_EMOJI.get(q['tier'], '▫️')} **{quest_title(q)}**\n{line}")
        text = "\n\n".join(blocks) if blocks else "No quests yet."
        bonus = f"🏆 Finish all {len(quests)} for a **{bonus_text(QUEST_BONUS, QUEST_BONUS_ITEMS)}** bonus"
        if self.state.get("bonus"):
            bonus += " • ✅ Claimed"
        text += f"\n\n{bonus}\n-# New quests <t:{int(reset.timestamp())}:R>"
        embed = discord.Embed(title="Weekly quests", description=text, color=GOLD)
        embed.set_footer(
            text=f"Rerolls used this week: {self.state.get('rerolls', 0)}/{reroll_limit()} • Buy reroll tokens in /{CLUB_GROUP} shop"
        )
        return embed

    async def reload(self):
        self.state, self.tokens = await quest_snapshot(self.user_id)
        self.sync()

    async def refresh(self):
        await self.reload()
        if self.message is not None:
            try:
                await self.message.edit(embed=self.make_embed(), view=self)
            except discord.HTTPException:
                pass

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("These aren't your quests. Run the command yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Claim rewards", emoji="🎁", style=discord.ButtonStyle.success)
    async def claim_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        text, frames, extra = await claim_quests(self.user_id)
        await self.reload()
        await interaction.edit_original_response(embed=self.make_embed(), view=self)
        await interaction.followup.send(text, ephemeral=True)
        if frames:
            await send_popups(interaction, extra, [], frames, 0, 0, True)
        if extra is not None:  # something was really claimed
            await fire_quest(self.user_id, {"kind": "claim"}, interaction)

    @discord.ui.button(label="Reroll a quest", emoji="🔄", style=discord.ButtonStyle.secondary)
    async def reroll_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Which quest do you want to swap?", view=RerollView(self), ephemeral=True)


class DailyQuestView(discord.ui.View):
    """/quests daily: today's quests with a Claim button."""

    def __init__(self, user_id: int, state: dict):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.state = state
        self.message = None
        self.sync()

    def sync(self):
        self.claim_button.disabled = not any(q["progress"] >= q["target"] and not q["claimed"] for q in self.state["quests"])

    def make_embed(self) -> discord.Embed:
        quests = self.state["quests"]
        blocks = []
        for q in quests:
            done = q["progress"] >= q["target"]
            reward = QUEST_REWARDS.get(q["tier"], 0)
            line = f"{quest_bar(q['progress'], q['target'])} {q['progress']}/{q['target']} • {coins_text(reward)}"
            if q["claimed"]:
                line += " • ✅ Claimed"
            elif done:
                line += " • 🎁 Ready to claim!"
            blocks.append(f"{QUEST_TIER_EMOJI.get(q['tier'], '▫️')} **{quest_title(q)}**\n{line}")
        text = "\n\n".join(blocks) if blocks else "No quests yet."
        bonus = f"🏆 Finish all {len(quests)} for a **{bonus_text(DAILY_QUEST_BONUS, DAILY_QUEST_BONUS_ITEMS)}** bonus"
        if self.state.get("bonus"):
            bonus += " • ✅ Claimed"
        text += f"\n\n{bonus}\n-# New quests <t:{int(lottery_reset().timestamp())}:R>"
        embed = discord.Embed(title="Daily quests", description=text, color=GOLD)
        embed.set_footer(text=f"Your bigger quests are in /{QUESTS_GROUP} weekly")
        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("These aren't your quests. Run the command yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Claim rewards", emoji="🎁", style=discord.ButtonStyle.success)
    async def claim_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        text = await claim_daily_quests(self.user_id)
        self.state = await daily_snapshot(self.user_id)
        self.sync()
        await interaction.edit_original_response(embed=self.make_embed(), view=self)
        await interaction.followup.send(text, ephemeral=True)


class ShootView(discord.ui.View):
    """Base for the solo penalty modes: the player picks left, middle or right and the keeper dives at random."""

    def __init__(self, user, passed: bool = False):
        super().__init__(timeout=PENALTY_IDLE_TIME)
        self.user = user
        self.passed = passed  # owns the Penalty Pass
        self.finished = False
        self.message = None
        self.last = ""
        self.dirs_scored: set[str] = set()  # directions you scored in (a Panenka counts as middle)
        self.panenkas = 0
        self.panenka_button = discord.ui.Button(label="Panenka", emoji="✨", style=discord.ButtonStyle.success)
        self.panenka_button.callback = self.panenka_pressed
        self.roll_panenka()

    def roll_panenka(self):
        """Every kick has a small chance of a secret Panenka button that always scores."""
        if self.panenka_button in self.children:
            self.remove_item(self.panenka_button)
        if random.random() < (PENALTY_PASS_PANENKA if self.passed else PANENKA_CHANCE):
            self.add_item(self.panenka_button)

    async def panenka_pressed(self, interaction: discord.Interaction):
        await self.shoot(interaction, "panenka")

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("This isn't your penalty. Run the command yourself!", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Left", emoji="⬅️", style=discord.ButtonStyle.primary)
    async def left_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.shoot(interaction, "left")

    @discord.ui.button(label="Middle", emoji="⬆️", style=discord.ButtonStyle.primary)
    async def middle_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.shoot(interaction, "middle")

    @discord.ui.button(label="Right", emoji="➡️", style=discord.ButtonStyle.primary)
    async def right_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.shoot(interaction, "right")

    async def shoot(self, interaction: discord.Interaction, direction: str):
        if self.finished:
            await interaction.response.send_message("This shootout is already over.", ephemeral=True)
            return
        if direction == "panenka":
            keeper = random.choice(("left", "right"))
            goal = True
            self.last = f"✨ You chipped a **Panenka** down the middle and the keeper dived **{keeper}**. ⚽ **GOAL!**"
        else:
            keeper = random.choice(DIRECTIONS)
            goal = keeper != direction
            self.last = f"You shot **{direction}** and the keeper dived **{keeper}**. " + (
                "⚽ **GOAL!**" if goal else "🧤 **Saved!**"
            )
        if goal:
            self.dirs_scored.add("middle" if direction == "panenka" else direction)
        if direction == "panenka":
            self.panenkas += 1
        self.roll_panenka()
        await self.after_kick(interaction, goal)

    async def after_kick(self, interaction: discord.Interaction, goal: bool):
        raise NotImplementedError

    async def finish(self, interaction: discord.Interaction | None = None, timed_out: bool = False):
        raise NotImplementedError

    async def on_timeout(self):
        if not self.finished:
            await self.finish(None, timed_out=True)

    async def show_final(self, interaction: discord.Interaction | None, embed: discord.Embed):
        if interaction is not None:
            await interaction.response.edit_message(embed=embed, view=None)
        elif self.message is not None:
            try:
                await self.message.edit(embed=embed, view=None)
            except discord.HTTPException:
                pass


class BotPenaltyView(ShootView):
    def __init__(self, user, long: bool = False, passed: bool = False, tries: str = ""):
        super().__init__(user, passed=passed)
        self.long = long
        self.kicks = PENALTY_LONG_KICKS if long else PENALTY_KICKS
        self.win_goals = (PENALTY_PASS_LONG_WIN_GOALS if passed else PENALTY_LONG_WIN_GOALS) if long else PENALTY_WIN_GOALS
        self.pack_size = PENALTY_LONG_PACK if long else PENALTY_BOT_PACK
        self.tries = tries  # the "tries left" line
        self.results: list[bool] = []

    def make_embed(self) -> discord.Embed:
        goals = sum(self.results)
        text = f"{shot_row(self.results, self.kicks)}\nScore: **{goals}/{self.kicks}**\n"
        if self.last:
            text += f"\n{self.last}\n"
        text += f"\nKick {len(self.results) + 1}/{self.kicks}: pick where to shoot!"
        if self.tries:
            text += f"\n\n{self.tries}"
        title = "Long penalty shootout vs the bot" if self.long else "Penalty shootout vs the bot"
        embed = discord.Embed(title=title, description=text)
        perfect = f", a perfect {self.kicks}/{self.kicks} wins {PENALTY_PERFECT_PACK}" if not self.long else ""
        embed.set_footer(
            text=f"{self.win_goals} or more goals wins a pack of {self.pack_size} clubs{perfect} • {PENALTY_BOT_COINS} coins per goal"
        )
        return embed

    async def after_kick(self, interaction: discord.Interaction, goal: bool):
        self.results.append(goal)
        if len(self.results) >= self.kicks:
            await self.finish(interaction)
        else:
            await interaction.response.edit_message(embed=self.make_embed(), view=self)

    async def finish(self, interaction: discord.Interaction | None = None, timed_out: bool = False):
        self.finished = True
        self.stop()
        goals = sum(self.results)
        coins = goals * PENALTY_BOT_COINS
        async with user_lock(self.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user.id)
            win = goals >= self.win_goals and not timed_out
            perfect = win and not self.long and goals >= self.kicks  # all 5 kicks scored: a bigger pack
            pack_size = PENALTY_PERFECT_PACK if perfect else self.pack_size
            bonus = PENALTY_PASS_COINS if win and self.passed else 0
            player.extra_data = with_penalty_result(player.extra_data, win)
            await player.asave(update_fields=["extra_data"])
            if settings.currency_name and coins + bonus:
                await player.add_money(coins + bonus)

        text = f"{shot_row(self.results, self.kicks)}\nFinal score: **{goals}/{self.kicks}**\n"
        if self.last:
            text += f"\n{self.last}\n"
        if timed_out:
            text += "\n⏱️ You took too long, so the shootout was called off."
        elif perfect:
            text += f"\n🏆 **Perfect shootout!** You scored every kick, so your pack has {pack_size} clubs instead of {self.pack_size}."
        elif win:
            text += f"\n🏆 **You win!** {self.win_goals} or more goals earns a pack of {self.pack_size} clubs."
        else:
            text += f"\nNot enough goals this time. You need {self.win_goals} to win."
        if settings.currency_name and coins:
            text += f"\n+{coins_text(coins)} for your goals."
        if settings.currency_name and bonus:
            text += f"\n🎟️ +{coins_text(bonus)} Penalty Pass win bonus."
        if self.tries:
            text += f"\n\n{self.tries}"
        title = "Long penalty shootout over" if self.long else "Penalty shootout over"
        embed = discord.Embed(title=title, description=text, color=GREEN if win else RED)
        await self.show_final(interaction, embed)

        pack_xp = 0
        if win and interaction is not None:
            try:
                lines, featured, data = await grant_pack(player, pack_size)
                pack_xp = getattr(lines, "xp", 0)
                if lines:
                    pack, file = pack_embed("Penalty prize pack opened!", lines, featured, data, "Free for winning")
                    await interaction.followup.send(content=self.user.mention, embed=pack, file=file)
            except Exception:
                log.exception("Could not open the penalty prize pack")
                await interaction.followup.send("Something went wrong opening your prize pack.")
        await fire_quest(
            self.user.id,
            dict(
                penalty_event(
                    "bot", self.results, win, self.dirs_scored, self.panenkas, len(self.results) >= self.kicks, long=self.long
                ),
                xp=pack_xp,
            ),
            interaction,
            message_channel(getattr(self, "message", None)),
        )


class FreeplayView(BotPenaltyView):
    """/penalty freeplay: like the bot shootout but no win rate and no cooldown. Goals pay a little (1 coin each, 5 for a win) and can get lucky."""

    def __init__(self, user, passed: bool = False):
        super().__init__(user, passed=passed)
        self.lucky = 0

    def make_embed(self) -> discord.Embed:
        embed = super().make_embed()
        embed.title = "Free play penalties"
        embed.set_footer(text=f"No cooldown • {FREEPLAY_COINS_GOAL} coin per goal, {FREEPLAY_COINS_WIN} for a win • every goal has a chance of a lucky club")
        return embed

    async def after_kick(self, interaction: discord.Interaction, goal: bool):
        if goal and random.random() < (FREEPLAY_PACK_CHANCE_PASS if self.passed else FREEPLAY_PACK_CHANCE):
            self.lucky += 1
        await super().after_kick(interaction, goal)

    async def finish(self, interaction: discord.Interaction | None = None, timed_out: bool = False):
        self.finished = True
        self.stop()
        goals = sum(self.results)
        win = goals >= PENALTY_WIN_GOALS and not timed_out
        coins = goals * FREEPLAY_COINS_GOAL + (FREEPLAY_COINS_WIN if win else 0) if settings.currency_name else 0
        if coins:
            try:
                async with user_lock(self.user.id):
                    player, _created = await Player.objects.aget_or_create(discord_id=self.user.id)
                    await player.add_money(coins)
            except Exception:
                log.exception("Could not pay the free play coins")
                coins = 0
        text = f"{shot_row(self.results)}\nFinal score: **{goals}/{PENALTY_KICKS}**\n"
        if self.last:
            text += f"\n{self.last}\n"
        if timed_out:
            text += "\n⏱️ You took too long, so the shootout was called off."
        elif win:
            text += "\n🏆 **You win!** Nice shooting."
        else:
            text += "\nNot enough goals this time. Run it back, it's free!"
        if coins:
            text += f"\n💰 **+{coins_text(coins)}**"
        if self.lucky:
            text += "\n🍀 **Lucky!** One of your goals found you a free club." if self.lucky == 1 else (
                f"\n🍀 **Lucky!** {self.lucky} of your goals found you a free club."
            )
        embed = discord.Embed(title="Free play over", description=text, color=GREEN if win else RED)
        await self.show_final(interaction, embed)
        await fire_quest(
            self.user.id,
            penalty_event("freeplay", self.results, win, self.dirs_scored, self.panenkas, len(self.results) >= PENALTY_KICKS),
            interaction,
        )

        for _ in range(self.lucky):
            try:
                async with user_lock(self.user.id):
                    player, _created = await Player.objects.aget_or_create(discord_id=self.user.id)
                    lines, featured, data = await grant_pack(player, FREEPLAY_PACK_SIZE)
                if not lines:
                    continue
                pack, file = pack_embed("Lucky club!", lines, featured, data, "A lucky bonus from free play")
                if interaction is not None:
                    await interaction.followup.send(content=self.user.mention, embed=pack, file=file)
                elif self.message is not None:
                    await self.message.channel.send(content=self.user.mention, embed=pack, file=file)
                if getattr(lines, "xp", 0):
                    await fire_quest(self.user.id, {"kind": "xp", "xp": lines.xp}, interaction)
            except Exception:
                log.exception("Could not open the lucky free play club")


class EndlessView(ShootView):
    def __init__(self, user, passed: bool = False, tries: str = ""):
        super().__init__(user, passed=passed)
        self.streak = 0
        self.lives = 1 if passed else 0  # misses that are forgiven: the Penalty Pass gives one second chance per run
        self.tries = tries  # the "tries left" line

    def make_embed(self) -> discord.Embed:
        text = f"Streak: **{self.streak}** {'⚽' * min(self.streak, 30)}\n"
        if self.last:
            text += f"\n{self.last}\n"
        if self.passed and self.lives:
            text += "\nPick where to shoot. 🎟️ Your Penalty Pass forgives your first miss!"
        else:
            text += "\nPick where to shoot. One miss and it's over!"
        if self.tries:
            text += f"\n\n{self.tries}"
        embed = discord.Embed(title="Endless penalties", description=text)
        embed.set_footer(
            text=f"{PENALTY_ENDLESS_COINS} coins for every goal • {PENALTY_ENDLESS_PACK_STREAK} in a row wins a club pack"
        )
        return embed

    async def after_kick(self, interaction: discord.Interaction, goal: bool):
        if goal:
            self.streak += 1
            await interaction.response.edit_message(embed=self.make_embed(), view=self)
        elif self.lives > 0:  # Penalty Pass: the first miss doesn't end the run
            self.lives -= 1
            self.last += "\n🎟️ **Penalty Pass second chance!** The miss doesn't count, keep going!"
            await interaction.response.edit_message(embed=self.make_embed(), view=self)
        else:
            await self.finish(interaction)

    async def finish(self, interaction: discord.Interaction | None = None, timed_out: bool = False):
        self.finished = True
        self.stop()
        earned_pack = self.streak >= PENALTY_ENDLESS_PACK_STREAK
        bonus = PENALTY_PASS_COINS if earned_pack and self.passed else 0
        coins = self.streak * PENALTY_ENDLESS_COINS
        new_record = False
        best = 0
        async with user_lock(self.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user.id)
            data = dict(player.extra_data or {})
            best = data.get(ENDLESS_BEST_KEY, 0)
            best = best if isinstance(best, int) else 0
            if self.streak > best:
                new_record = True
                best = self.streak
                data[ENDLESS_BEST_KEY] = best
                player.extra_data = data
                await player.asave(update_fields=["extra_data"])
            if settings.currency_name and coins + bonus:
                await player.add_money(coins + bonus)

        text = f"Final streak: **{self.streak}** {'⚽' * min(self.streak, 30)}\n"
        if self.last:
            text += f"\n{self.last}\n"
        if timed_out:
            text += "\n⏱️ You took too long, so the run ended."
        if settings.currency_name and coins:
            text += f"\n+{coins_text(coins)}."
        if new_record and self.streak:
            text += "\n🏅 **New personal best!**"
        else:
            text += f"\nYour best: **{best}**"
        if earned_pack:
            text += f"\n🎁 {PENALTY_ENDLESS_PACK_STREAK} in a row! You earned a club pack."
        if settings.currency_name and bonus:
            text += f"\n🎟️ +{coins_text(bonus)} Penalty Pass win bonus."
        if self.tries:
            text += f"\n\n{self.tries}"
        embed = discord.Embed(title="Endless penalties over", description=text, color=GOLD)
        await self.show_final(interaction, embed)

        pack_xp = 0
        if earned_pack:
            try:
                lines, featured, data = await grant_pack(player, PENALTY_ENDLESS_PACK)
                pack_xp = getattr(lines, "xp", 0)
                if lines:
                    pack, file = pack_embed("Endless prize pack opened!", lines, featured, data, "Free for your streak")
                    if interaction is not None:
                        await interaction.followup.send(content=self.user.mention, embed=pack, file=file)
                    elif self.message is not None:
                        await self.message.channel.send(content=self.user.mention, embed=pack, file=file)
            except Exception:
                log.exception("Could not open the endless prize pack")
        await fire_quest(
            self.user.id,
            dict(penalty_event("endless", [], False, self.dirs_scored, self.panenkas, True, streak=self.streak), xp=pack_xp),
            interaction,
            message_channel(getattr(self, "message", None)),
        )


# ---------------------------------------------------------------------------
# /penalty goalkeeper
# ---------------------------------------------------------------------------

KEEPER_ZONES = ("top left", "top middle", "top right", "bottom left", "bottom middle", "bottom right")  # row by row
KEEPER_ARROWS = ("↖️", "⬆️", "↗️", "↙️", "⬇️", "↘️")
KEEPER_RUNUP = (  # what the commentator says about the run-up, naming one of the 6 boxes ({zone} is e.g. "top left")
    "He keeps glancing at the **{zone}**...",
    "His eyes are fixed on the **{zone}** of the goal.",
    "He's lining it up towards the **{zone}**.",
    "His run-up is aiming for the **{zone}**.",
)
KEEPER_MISS_LINES = (
    "🚀 **He skied it over the bar!** Point to the keeper.",
    "😱 **Off the post and out!** He's missed the goal completely. Point to the keeper.",
    "🌬️ **Miles wide!** He's put it nowhere near the goal. Point to the keeper.",
    "🏟️ **Into the stands!** He's blazed it high and wide. Point to the keeper.",
)
KEEPER_SAVE_LINES = (
    "🧤 **SAVE!** You read it perfectly. He put it **{ball}** and you were there!",
    "🧤 **WHAT A SAVE!** Down to your **{dive}** and you pushed it away!",
    "🧤 **Stopped!** He went **{ball}** and you guessed right.",
)
KEEPER_FINGER_LINES = (
    "🧤 **Fingertip save!** You dived **{dive}**, he put it **{ball}** and you just got a glove to it!",
    "🧤 **Just got there!** Stretching to your **{dive}**, you tipped his **{ball}** shot away with your fingertips!",
    "🧤 **Unbelievable reach!** Fingertips on it as it flew **{ball}**!",
)
KEEPER_NEAR_LINES = (
    "⚽ **GOAL!** You dived **{dive}** and just missed it as it went **{ball}**. So close!",
    "⚽ **GOAL!** Your glove brushed it but it crept in **{ball}**. Agonising!",
)
KEEPER_GOAL_LINES = (
    "⚽ **GOAL!** You dived **{dive}** but he put it **{ball}**.",
    "⚽ **GOAL!** Wrong way: you went **{dive}** and it flew **{ball}**.",
    "⚽ **GOAL!** He sent you the wrong way. It went **{ball}**.",
)


def keeper_near(a: int, b: int) -> bool:
    """Are two of the 6 zones next to each other? (Same row and one column apart, or the same column. Corners don't count.)"""
    if a == b:
        return False
    row_a, col_a = divmod(a, 3)
    row_b, col_b = divmod(b, 3)
    return (row_a == row_b and abs(col_a - col_b) == 1) or (col_a == col_b and row_a != row_b)


def keeper_hint_zone(target: int) -> int:
    """Which of the 6 boxes the run-up hint names. It is the right one KEEPER_HINT_ACCURACY of the time, otherwise another box."""
    if random.random() < KEEPER_HINT_ACCURACY:
        return target
    return random.choice([other for other in range(len(KEEPER_ZONES)) if other != target])


def keeper_totals(extra_data) -> tuple[int, int]:
    """(saves, games) a player has made in /penalty goalkeeper."""
    raw = (extra_data or {}).get(QSTATS_KEY)
    if not isinstance(raw, dict):
        return 0, 0
    try:
        return max(0, int(raw.get("keeper_saves", 0) or 0)), max(0, int(raw.get("keeper_games", 0) or 0))
    except (TypeError, ValueError):
        return 0, 0


class KeeperView(discord.ui.View):
    """/penalty goalkeeper: the bot takes 5 penalties, you pick a zone to dive to."""

    def __init__(self, user, passed: bool = False, tries: str = ""):
        super().__init__(timeout=PENALTY_IDLE_TIME)
        self.user = user
        self.passed = passed  # owns the Penalty Pass
        self.tries = tries  # the "tries left" line
        self.finished = False
        self.message = None
        self.last = ""
        self.hint_line = ""
        self.hint_used = False
        self.saved: list[bool] = []
        self.fingertips = 0
        self.misses = 0  # shots the taker put off target
        self.target = random.randrange(len(KEEPER_ZONES))  # where the next shot is going
        for zone in range(len(KEEPER_ZONES)):
            button = discord.ui.Button(
                label=KEEPER_ZONES[zone].capitalize(), emoji=KEEPER_ARROWS[zone], style=discord.ButtonStyle.primary, row=zone // 3
            )
            button.callback = self.make_callback(zone)
            self.add_item(button)
        self.hint_button = discord.ui.Button(label="Read the run-up (1 left)", emoji="👀", style=discord.ButtonStyle.secondary, row=2)
        self.hint_button.callback = self.hint_pressed
        self.add_item(self.hint_button)

    def make_callback(self, zone: int):
        async def callback(interaction: discord.Interaction):
            await self.dive(interaction, zone)

        return callback

    def make_embed(self) -> discord.Embed:
        saves = sum(self.saved)
        conceded = [not result for result in self.saved]
        text = f"{shot_row(conceded, KEEPER_SHOTS)}\nSaves: **{saves}** (you need {KEEPER_WIN_SAVES} to win)\n"
        if self.last:
            text += f"\n{self.last}\n"
        if self.hint_line:
            text += f"\n{self.hint_line}\n"
        text += f"\nShot {len(self.saved) + 1}/{KEEPER_SHOTS}: pick where to dive!"
        if self.tries:
            text += f"\n\n{self.tries}"
        embed = discord.Embed(title="Penalty goalkeeper", description=text)
        embed.set_footer(
            text=f"{KEEPER_WIN_SAVES} or more saves wins a pack of {KEEPER_PACK} clubs • {KEEPER_SAVE_COINS} coins per save • "
            f"save all {KEEPER_SHOTS} for a clean sheet"
        )
        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("This isn't your penalty. Run the command yourself!", ephemeral=True)
            return False
        return True

    async def hint_pressed(self, interaction: discord.Interaction):
        if self.finished:
            await interaction.response.send_message("This game is already over.", ephemeral=True)
            return
        if self.hint_used:
            await interaction.response.send_message("You already read the run-up this game.", ephemeral=True)
            return
        self.hint_used = True
        self.hint_line = "👀 " + random.choice(KEEPER_RUNUP).format(zone=KEEPER_ZONES[keeper_hint_zone(self.target)])
        self.hint_button.disabled = True
        self.hint_button.label = "Run-up read (0 left)"
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    async def dive(self, interaction: discord.Interaction, zone: int):
        if self.finished:
            await interaction.response.send_message("This game is already over.", ephemeral=True)
            return
        ball = self.target
        names = {"dive": KEEPER_ZONES[zone], "ball": KEEPER_ZONES[ball]}
        near = keeper_near(zone, ball)
        if random.random() < KEEPER_MISS_CHANCE:  # he missed the goal altogether: it counts as a save, whatever you did
            saved = True
            self.misses += 1
            self.last = random.choice(KEEPER_MISS_LINES)
        elif zone == ball:
            saved = True
            self.last = random.choice(KEEPER_SAVE_LINES).format(**names)
        elif near and random.random() < KEEPER_NEAR_CHANCE:
            saved = True
            self.fingertips += 1
            self.last = random.choice(KEEPER_FINGER_LINES).format(**names)
        else:
            saved = False
            self.last = random.choice(KEEPER_NEAR_LINES if near else KEEPER_GOAL_LINES).format(**names)
        self.saved.append(saved)
        self.hint_line = ""
        if len(self.saved) >= KEEPER_SHOTS:
            await self.finish(interaction)
            return
        self.target = random.randrange(len(KEEPER_ZONES))
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    async def on_timeout(self):
        if not self.finished:
            await self.finish(None, timed_out=True)

    async def show_final(self, interaction: discord.Interaction | None, embed: discord.Embed):
        if interaction is not None:
            await interaction.response.edit_message(embed=embed, view=None)
        elif self.message is not None:
            try:
                await self.message.edit(embed=embed, view=None)
            except discord.HTTPException:
                pass

    async def finish(self, interaction: discord.Interaction | None = None, timed_out: bool = False):
        self.finished = True
        self.stop()
        saves = sum(self.saved)
        completed = len(self.saved) >= KEEPER_SHOTS
        win = saves >= KEEPER_WIN_SAVES and not timed_out
        clean = completed and saves == KEEPER_SHOTS and not timed_out
        coins = saves * KEEPER_SAVE_COINS
        bonus = PENALTY_PASS_COINS if win and self.passed else 0
        clean_coins = KEEPER_CLEAN_COINS if clean else 0
        pack_size = KEEPER_CLEAN_PACK if clean else KEEPER_PACK
        async with user_lock(self.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user.id)
            data = with_penalty_result(player.extra_data, win)
            raw = data.get(QSTATS_KEY)
            stats = dict(raw) if isinstance(raw, dict) else {}
            stats["keeper_saves"] = int(stats.get("keeper_saves", 0) or 0) + saves
            stats["keeper_games"] = int(stats.get("keeper_games", 0) or 0) + 1
            data[QSTATS_KEY] = stats
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])
            if settings.currency_name and coins + bonus + clean_coins:
                await player.add_money(coins + bonus + clean_coins)

        text = f"{shot_row([not result for result in self.saved], KEEPER_SHOTS)}\nFinal saves: **{saves}/{KEEPER_SHOTS}**\n"
        if self.last:
            text += f"\n{self.last}\n"
        if timed_out:
            text += "\n⏱️ You took too long, so the game was called off."
        elif clean:
            text += f"\n✨ **CLEAN SHEET!** You saved every shot. That earns a pack of {KEEPER_CLEAN_PACK} clubs instead!"
        elif win:
            text += f"\n🏆 **You win!** {KEEPER_WIN_SAVES} or more saves earns a pack of {KEEPER_PACK} clubs."
        else:
            text += f"\nNot enough saves this time. You need {KEEPER_WIN_SAVES} to win."
        if settings.currency_name and coins:
            text += f"\n+{coins_text(coins)} for your saves."
        if settings.currency_name and clean_coins:
            text += f"\n✨ +{coins_text(clean_coins)} clean sheet bonus."
        if settings.currency_name and bonus:
            text += f"\n🎟️ +{coins_text(bonus)} Penalty Pass win bonus."
        if self.fingertips:
            text += f"\n🧤 Fingertip saves: **{self.fingertips}**"
        if self.misses:
            text += f"\n🚀 Off-target misses: **{self.misses}** (these count as saves)"
        if self.tries:
            text += f"\n\n{self.tries}"
        embed = discord.Embed(title="Penalty goalkeeper over", description=text, color=GREEN if win else RED)
        await self.show_final(interaction, embed)

        pack_xp = 0
        if win:
            try:
                lines, featured, image = await grant_pack(player, pack_size)
                pack_xp = getattr(lines, "xp", 0)
                if lines:
                    pack, file = pack_embed(
                        "Goalkeeper prize pack opened!", lines, featured, image,
                        "Free for your clean sheet" if clean else "Free for winning",
                    )
                    if interaction is not None:
                        await interaction.followup.send(content=self.user.mention, embed=pack, file=file)
                    elif self.message is not None:
                        await self.message.channel.send(content=self.user.mention, embed=pack, file=file)
            except Exception:
                log.exception("Could not open the goalkeeper prize pack")
        await fire_quest(
            self.user.id,
            dict(keeper_event(self.saved, self.fingertips, win, completed), xp=pack_xp),
            interaction,
            message_channel(getattr(self, "message", None)),
        )


class PickView(discord.ui.View):
    """The private buttons a player uses to pick a direction in /penalty friend."""

    def __init__(self, match: "FriendMatch", user_id: int, kick_id: int, panenka: bool = False):
        super().__init__(timeout=PENALTY_PICK_TIME + 5)
        self.match = match
        self.user_id = user_id
        self.kick_id = kick_id
        if panenka:
            button = discord.ui.Button(label="Panenka", emoji="✨", style=discord.ButtonStyle.success)
            button.callback = self.panenka_pressed
            self.add_item(button)

    async def panenka_pressed(self, interaction: discord.Interaction):
        await self.match.submit(interaction, self.user_id, "panenka", self.kick_id)

    @discord.ui.button(label="Left", emoji="⬅️", style=discord.ButtonStyle.primary)
    async def left_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.match.submit(interaction, self.user_id, "left", self.kick_id)

    @discord.ui.button(label="Middle", emoji="⬆️", style=discord.ButtonStyle.primary)
    async def middle_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.match.submit(interaction, self.user_id, "middle", self.kick_id)

    @discord.ui.button(label="Right", emoji="➡️", style=discord.ButtonStyle.primary)
    async def right_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.match.submit(interaction, self.user_id, "right", self.kick_id)


class FriendMatch(discord.ui.View):
    """A penalty shootout between two players. Each kick, both pick a direction in secret."""

    def __init__(self, challenger, opponent, bet: int, passes=(False, False)):
        super().__init__(timeout=None)
        self.passes = list(passes)  # which players own the Penalty Pass
        self.last_interaction = None
        self.players = [challenger, opponent]
        self.ids = [challenger.id, opponent.id]
        self.bet = bet
        self.scores = [0, 0]
        self.history: list[list[bool]] = [[], []]
        self.kick = 0  # kicks taken so far (even numbers: the challenger shoots)
        self.kick_id = 0
        self.picks: dict[int, str] = {}
        self.auto: set[int] = set()
        self.timeouts = {challenger.id: 0, opponent.id: 0}
        self.resolving = False
        self.finished = False
        self.last = ""
        self.message = None
        self.timer = None
        self.panenka_ready = random.random() < self.panenka_chance(0)  # does this kick's shooter get the secret button?
        self.dirs: list[set[str]] = [set(), set()]  # directions each player scored in
        self.panenkas = [0, 0]

    def panenka_chance(self, index: int) -> float:
        return PENALTY_PASS_PANENKA if self.passes[index] else PANENKA_CHANCE

    @property
    def shooter_index(self) -> int:
        return self.kick % 2

    @property
    def shooter(self):
        return self.players[self.shooter_index]

    @property
    def keeper(self):
        return self.players[1 - self.shooter_index]

    def rows(self) -> str:
        lines = []
        for index, player in enumerate(self.players):
            lines.append(f"**{player.display_name}**: {shot_row(self.history[index])} - {self.scores[index]}")
        return "\n".join(lines)

    def make_embed(self) -> discord.Embed:
        a, b = self.players
        text = self.rows() + "\n"
        if self.last:
            text += f"\n{self.last}\n"
        each = self.kick // 2 + 1
        sudden = " (sudden death!)" if self.kick >= 2 * PENALTY_KICKS else ""
        text += (
            f"\n**Kick {each}{sudden}:** {self.shooter.mention} shoots, {self.keeper.mention} keeps.\n"
            f"Both of you press **Pick your move**. You have {PENALTY_PICK_TIME} seconds."
        )
        embed = discord.Embed(title=f"Penalty shootout: {a.display_name} vs {b.display_name}", description=text)
        if self.bet:
            embed.set_footer(text=f"Bet: {self.bet} {settings.currency_name} each, winner takes {2 * self.bet}")
        return embed

    def start_timer(self):
        self.timer = asyncio.create_task(self.kick_timer(self.kick_id))

    async def refresh(self):
        if self.message is None:
            return
        try:
            await self.message.edit(embed=self.make_embed(), view=self)
        except discord.HTTPException:
            pass

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id not in self.ids:
            await interaction.response.send_message("You're not in this match.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Pick your move", emoji="🎯", style=discord.ButtonStyle.primary)
    async def pick_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        user = interaction.user
        if self.finished or self.resolving:
            await interaction.response.send_message("Hold on, the kick is being settled.", ephemeral=True)
            return
        if user.id in self.picks:
            await interaction.response.send_message("You're already locked in for this kick.", ephemeral=True)
            return
        if user.id == self.shooter.id:
            text = "⚽ Where do you want to **shoot**?"
        else:
            text = "🧤 Where do you want to **dive**?"
        panenka = user.id == self.shooter.id and self.panenka_ready
        await interaction.response.send_message(text, view=PickView(self, user.id, self.kick_id, panenka), ephemeral=True)

    async def submit(self, interaction: discord.Interaction, user_id: int, direction: str, kick_id: int):
        if self.finished or kick_id != self.kick_id or self.resolving:
            await interaction.response.edit_message(content="That kick is already over.", view=None)
            return
        if user_id in self.picks:
            await interaction.response.edit_message(content="You're already locked in.", view=None)
            return
        self.picks[user_id] = direction
        self.last_interaction = interaction
        await interaction.response.edit_message(
            content=f"Locked in: **{direction}** {DIRECTION_EMOJI.get(direction, '✨')}", view=None
        )
        if len(self.picks) == 2 and not self.resolving:
            self.resolving = True
            await self.resolve()

    async def kick_timer(self, kick_id: int):
        await asyncio.sleep(PENALTY_PICK_TIME)
        if self.finished or kick_id != self.kick_id or self.resolving:
            return
        self.resolving = True
        for player in self.players:
            if player.id not in self.picks:
                self.picks[player.id] = random.choice(DIRECTIONS)
                self.auto.add(player.id)
                self.timeouts[player.id] += 1
        gone = [player for player in self.players if self.timeouts[player.id] >= 2]
        if len(gone) == 2:
            await self.cancel()
        elif len(gone) == 1:
            winner = 1 - self.players.index(gone[0])
            await self.finish(winner, forfeit=gone[0])
        else:
            await self.resolve()

    async def resolve(self):
        if self.timer is not None and self.timer is not asyncio.current_task():
            self.timer.cancel()
        index = self.shooter_index
        shooter, keeper = self.shooter, self.keeper
        shot = self.picks[shooter.id]
        dive = self.picks[keeper.id]
        goal = shot == "panenka" or shot != dive
        self.history[index].append(goal)
        if goal:
            self.dirs[index].add("middle" if shot == "panenka" else shot)
        if shot == "panenka":
            self.panenkas[index] += 1
        if goal:
            self.scores[index] += 1
        if shot == "panenka":
            if dive == "middle":
                # The keeper stayed in the middle, so he crouched and the chip sailed over him.
                self.last = (
                    f"✨ {shooter.display_name} chipped a **Panenka** down the middle. "
                    f"{keeper.display_name} crouched and was too low to reach it! ⚽ **GOAL!**"
                )
            else:
                self.last = (
                    f"✨ {shooter.display_name} chipped a **Panenka** down the middle "
                    f"and {keeper.display_name} dived **{dive}**. ⚽ **GOAL!**"
                )
        else:
            self.last = (
                f"{shooter.display_name} shot **{shot}** and {keeper.display_name} dived **{dive}**. "
                + ("⚽ **GOAL!**" if goal else "🧤 **Saved!**")
            )
        for player in self.players:
            if player.id not in self.auto:
                self.timeouts[player.id] = 0
        self.kick += 1
        self.kick_id += 1
        self.panenka_ready = random.random() < self.panenka_chance(self.shooter_index)
        self.picks = {}
        self.auto = set()
        self.resolving = False

        if self.kick % 2 == 0 and self.kick >= 2 * PENALTY_KICKS and self.scores[0] != self.scores[1]:
            await self.finish(0 if self.scores[0] > self.scores[1] else 1)
            return
        await self.refresh()
        self.start_timer()

    async def refund(self):
        if not (self.bet and settings.currency_name):
            return
        for player in self.players:
            async with user_lock(player.id):
                row, _ = await Player.objects.aget_or_create(discord_id=player.id)
                await row.add_money(self.bet)

    async def cancel(self):
        self.finished = True
        self.stop()
        try:
            await self.refund()
        except Exception:
            log.exception("Could not refund the penalty bet")
        embed = discord.Embed(
            title="Penalty shootout cancelled",
            description="Nobody picked for two kicks in a row." + (" The bets were refunded." if self.bet else ""),
            color=RED,
        )
        if self.message is not None:
            try:
                await self.message.edit(embed=embed, view=None)
            except discord.HTTPException:
                pass

    async def finish(self, winner_index: int, forfeit=None):
        self.finished = True
        self.stop()
        if self.timer is not None and self.timer is not asyncio.current_task():
            self.timer.cancel()
        winner = self.players[winner_index]
        loser = self.players[1 - winner_index]

        text = self.rows() + "\n"
        if self.last:
            text += f"\n{self.last}\n"
        if forfeit is not None:
            text += f"\n⏱️ {forfeit.display_name} stopped picking and forfeits the match."
        text += f"\n🏆 **{winner.display_name} wins!**"
        pack = None
        try:
            async with user_lock(loser.id):
                loser_row, _ = await Player.objects.aget_or_create(discord_id=loser.id)
                loser_row.extra_data = with_penalty_result(loser_row.extra_data, False)
                await loser_row.asave(update_fields=["extra_data"])
        except Exception:
            log.exception("Could not record the penalty result")
        async with user_lock(winner.id):
            player, _ = await Player.objects.aget_or_create(discord_id=winner.id)
            player.extra_data = with_penalty_result(player.extra_data, True)
            await player.asave(update_fields=["extra_data"])
            if self.bet and settings.currency_name:
                pot = 2 * self.bet
                await player.add_money(pot)
                text += f"\n+{pot} {settings.currency_name} from the bet. {loser.display_name} loses their {self.bet}."
            if settings.currency_name and self.passes[winner_index]:
                await player.add_money(PENALTY_PASS_COINS)
                text += f"\n🎟️ +{PENALTY_PASS_COINS} {settings.currency_name} Penalty Pass win bonus for {winner.display_name}."
        pack_xp = 0
        try:
            lines, featured, data = await grant_pack(player, PENALTY_FRIEND_PACK)
            pack_xp = getattr(lines, "xp", 0)
            if lines:
                pack = pack_embed("Winner's club pack opened!", lines, featured, data, "Free for winning")
        except Exception:
            log.exception("Could not open the penalty prize pack")

        embed = discord.Embed(title="Penalty shootout over", description=text, color=GREEN)
        if self.message is not None:
            try:
                await self.message.edit(embed=embed, view=None)
            except discord.HTTPException:
                pass
            if pack is not None:
                await self.message.channel.send(content=winner.mention, embed=pack[0], file=pack[1])
        last = self.last_interaction
        for position, person in enumerate(self.players):
            await fire_quest(
                person.id,
                dict(
                    penalty_event(
                        "friend", self.history[position], position == winner_index, self.dirs[position],
                        self.panenkas[position], True,
                    ),
                    xp=pack_xp if position == winner_index else 0,
                ),
                last if last is not None and last.user.id == person.id else None,
                message_channel(getattr(self, "message", None)),
            )


class ChallengeView(discord.ui.View):
    def __init__(self, challenger, opponent, bet: int):
        super().__init__(timeout=PENALTY_REQUEST_TIME)
        self.challenger = challenger
        self.opponent = opponent
        self.bet = bet
        self.message = None
        self.done = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id not in (self.challenger.id, self.opponent.id):
            await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        if self.done or self.message is None:
            return
        try:
            await self.message.edit(content=f"{self.opponent.mention} didn't answer in time, so the challenge expired.", view=None)
        except discord.HTTPException:
            pass

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.opponent.id:
            await interaction.response.send_message(f"Only {self.opponent.display_name} can accept.", ephemeral=True)
            return
        self.done = True
        self.stop()
        await interaction.response.defer()

        error = None
        first, second = sorted((self.challenger.id, self.opponent.id))
        async with user_lock(first):
            async with user_lock(second):
                rows = {}
                for user in (self.challenger, self.opponent):
                    rows[user.id], _ = await Player.objects.aget_or_create(discord_id=user.id)
                for user in (self.challenger, self.opponent):
                    ready = penalty_wait(rows[user.id].extra_data, "friend")
                    if ready and error is None:
                        error = f"{user.mention}: {cooldown_text(ready, 'friend')}"
                charged = []
                if error is None and self.bet:
                    for user in (self.challenger, self.opponent):
                        try:
                            if not settings.currency_name:
                                raise ValueError
                            await rows[user.id].remove_money(self.bet)
                            charged.append(user.id)
                        except ValueError:
                            error = f"{user.mention} doesn't have {self.bet} coins for the bet any more."
                            break
                    if error is not None:
                        for user_id in charged:
                            await rows[user_id].add_money(self.bet)
                if error is None:
                    for user in (self.challenger, self.opponent):
                        row = rows[user.id]
                        row.extra_data = with_penalty_cooldown(row.extra_data, "friend")
                        await row.asave(update_fields=["extra_data"])

        if error is not None:
            await interaction.edit_original_response(content=error, embed=None, view=None)
            return

        match = FriendMatch(
            self.challenger, self.opponent, self.bet,
            (has_pass(rows[self.challenger.id].extra_data), has_pass(rows[self.opponent.id].extra_data)),
        )
        await interaction.edit_original_response(content=None, embed=match.make_embed(), view=match)
        match.message = interaction.message
        match.start_timer()

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.done = True
        self.stop()
        if interaction.user.id == self.opponent.id:
            text = f"{self.opponent.display_name} declined the challenge."
        else:
            text = f"{self.challenger.display_name} cancelled the challenge."
        await interaction.response.edit_message(content=text, embed=None, view=None)


# ---------------------------------------------------------------------------
# /club puzzle
# ---------------------------------------------------------------------------


def fit_logo(data: bytes, width: int, height: int) -> Image.Image:
    """The plain logo (no card background, no tier), trimmed to its edges and scaled to fit a width x height area."""
    with Image.open(io.BytesIO(data)) as source:
        logo = source.convert("RGBA")
    box = logo.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox()
    if box:
        logo = logo.crop(box)
    scale = min(width / logo.width, height / logo.height)
    return logo.resize(
        (max(PUZZLE_GRID, round(logo.width * scale)), max(PUZZLE_GRID, round(logo.height * scale))), Image.LANCZOS
    )


def puzzle_logo(data: bytes) -> Image.Image:
    inner = PUZZLE_SIZE - 2 * PUZZLE_PAD
    return fit_logo(data, inner, inner)


def puzzle_box(size, index: int):
    """Where square number `index` (0 to 15, left to right, top to bottom) sits on a logo of this size."""
    row, col = divmod(index, PUZZLE_GRID)
    width, height = size
    return (
        round(col * width / PUZZLE_GRID),
        round(row * height / PUZZLE_GRID),
        round((col + 1) * width / PUZZLE_GRID),
        round((row + 1) * height / PUZZLE_GRID),
    )


def puzzle_fills(logo: Image.Image) -> list[float]:
    """For every square, the share of it that holds logo (0 = empty)."""
    alpha = logo.getchannel("A").point(lambda v: 255 if v > 40 else 0)
    fills = []
    for index in range(PUZZLE_GRID * PUZZLE_GRID):
        cell = alpha.crop(puzzle_box(logo.size, index))
        area = max(1, cell.width * cell.height)
        fills.append(cell.histogram()[255] / area)
    return fills


def puzzle_order(fills: list[float]) -> list[int]:
    """The order squares are revealed in. Only squares that really contain logo are used, so you never get an empty one."""
    wanted = PUZZLE_REVEAL[-1]
    usable = [index for index, fill in enumerate(fills) if fill >= PUZZLE_MIN_FILL]
    if len(usable) < wanted:  # a very small logo: use the fullest squares instead
        usable = sorted(range(len(fills)), key=lambda index: fills[index], reverse=True)[:wanted]
    strong = [index for index in usable if fills[index] >= PUZZLE_FIRST_FILL] or usable
    first = random.choice(strong)
    rest = [index for index in usable if index != first]
    random.shuffle(rest)
    return [first] + rest[: wanted - 1]


def render_puzzle(data: bytes, order: list[int], count: int, full: bool = False, blur: float = 0) -> bytes:
    """The puzzle picture: the first `count` squares of the logo on a plain background, everything else empty."""
    logo = puzzle_logo(data)
    canvas = Image.new("RGB", (PUZZLE_SIZE, PUZZLE_SIZE), PUZZLE_BG)
    ox = (PUZZLE_SIZE - logo.width) // 2
    oy = (PUZZLE_SIZE - logo.height) // 2
    if full:
        canvas.paste(logo, (ox, oy), logo)
    else:
        for index in order[:count]:
            box = puzzle_box(logo.size, index)
            piece = logo.crop(box)
            canvas.paste(piece, (ox + box[0], oy + box[1]), piece)
    if blur and not full:
        canvas = canvas.filter(ImageFilter.GaussianBlur(blur))
    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


def fragment_canvas(data: bytes | None, have, width: int, height: int, pad: int = PUZZLE_PAD, finished_tier: str | None = None) -> Image.Image:
    """A league logo with only the fragments in `have` showing (no gaps between neighbours). One big ? if there are none.
    finished_tier (the gallery passes it): when all the fragments are there, the logo gets a special background: the art of that tier
    (the rarest version the player owns of a club of the league), or a gold design when it is "" (only normal clubs)."""
    canvas = Image.new("RGB", (width, height), PUZZLE_BG)
    shown = False
    if data is not None and have:
        try:
            logo = fit_logo(data, width - 2 * pad, height - 2 * pad)
            ox, oy = (width - logo.width) // 2, (height - logo.height) // 2
            if finished_tier is not None and len(set(have)) >= FRAGMENT_COUNT:
                try:
                    lb = load_sibling("logobg")
                    canvas = lb.shade(lb.background(width, height, finished_tier), (ox, oy, ox + logo.width, oy + logo.height)) if finished_tier else lb.background(width, height, "")
                except Exception:
                    log.exception("Could not draw the background of a finished logo")
            for index in sorted(have):
                box = puzzle_box(logo.size, index)
                piece = logo.crop(box)
                canvas.paste(piece, (ox + box[0], oy + box[1]), piece)
            shown = True
        except Exception:
            log.exception("Could not draw the logo fragments")
    if not shown:
        font = get_font(int(min(width, height) * 0.55))
        pen = ImageDraw.Draw(canvas)
        left, top, right, bottom = pen.textbbox((0, 0), "?", font=font)
        pen.text(((width - (right - left)) / 2 - left, (height - (bottom - top)) / 2 - top), "?", font=font, fill=(130, 134, 148))
    return canvas


def render_fragments(data: bytes | None, have, width: int, height: int) -> bytes:
    out = io.BytesIO()
    fragment_canvas(data, have, width, height).save(out, format="PNG")
    return out.getvalue()


def make_puzzle(data: bytes) -> list[int]:
    return puzzle_order(puzzle_fills(puzzle_logo(data)))


def read_puzzle_state(extra_data, key: str = PUZZLE_KEY):
    """(state dict, when it was started) for the player's current puzzle (or hard puzzle with HARDPUZZLE_KEY), or None."""
    raw = (extra_data or {}).get(key)
    if not isinstance(raw, dict):
        return None
    try:
        started = datetime.fromisoformat(raw["started"])
        if not isinstance(raw["club_id"], int) or not isinstance(raw["tries"], int):
            return None
        if raw["status"] not in ("active", "won", "lost") or not isinstance(raw["order"], list):
            return None
    except (KeyError, ValueError, TypeError):
        return None
    return raw, started


def puzzle_embed(club: Club, state: dict, started: datetime, note: str = "", is_new: bool = False) -> discord.Embed:
    ready = int((started + PUZZLE_COOLDOWN).timestamp())
    status = state["status"]
    tries = state["tries"]
    if status == "won":
        lines = [f"🎉 You got it on try **{state['won_try']}**! It was **{club.name}**."]
        lines.append(f"{'(New) ' if is_new else ''}The club is yours" + (
            f", plus **{coins_text(PUZZLE_REWARDS[state['won_try'] - 1])}**." if settings.currency_name else "."
        ))
        lines.append(f"\nNext puzzle <t:{ready}:R>")
        embed = discord.Embed(title="Club puzzle: solved!", description="\n".join(lines), color=GREEN)
    elif status == "lost":
        text = f"❌ Out of tries! It was **{club.name}**."
        if settings.currency_name and PUZZLE_LOSS_COINS:
            text += f"\nYou get **{coins_text(PUZZLE_LOSS_COINS)}** for playing, but not the club."
        embed = discord.Embed(
            title="Club puzzle: failed", description=f"{text}\n\nNext puzzle <t:{ready}:R>", color=RED
        )
    else:
        shown = min(PUZZLE_REVEAL[tries], len(state["order"]))  # a puzzle started before an update may have fewer squares
        lines = []
        if note:
            lines.append(note + "\n")
        lines.append("Which club is this logo?")
        lines.append(f"\n**Try {tries + 1} of {PUZZLE_TRIES}** • {shown} of {PUZZLE_GRID * PUZZLE_GRID} squares shown")
        if settings.currency_name:
            lines.append(f"Win now: the club + **{coins_text(PUZZLE_REWARDS[tries])}**")
        else:
            lines.append("Win now: the club")
        lines.append("-# Skipping a turn uses up a try. A wrong guess uses one too.")
        lines.append(f"-# New puzzle <t:{ready}:R>")
        embed = discord.Embed(title="Club puzzle", description="\n".join(lines), color=discord.Color.blurple())
    return embed


class PuzzleModal(discord.ui.Modal, title="Which club is this?"):
    answer = discord.ui.TextInput(label="Club name", placeholder="Type your answer", max_length=100)

    def __init__(self, puzzle: "PuzzleView"):
        super().__init__()
        self.puzzle = puzzle

    async def on_submit(self, interaction: discord.Interaction):
        await self.puzzle.turn(interaction, self.answer.value)

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error in the puzzle guess", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("Something went wrong.", ephemeral=True)


class PuzzleView(discord.ui.View):
    """One player's puzzle. The progress lives in the player's saved data, so it survives restarts."""

    def __init__(self, user_id: int, club: Club, data: bytes, state: dict, started: datetime):
        super().__init__(timeout=600)
        self.user_id = user_id
        self.club = club
        self.data = data
        self.answers = accepted_answers(club)
        self.state = state
        self.started = started
        self.message = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your puzzle. Run /club puzzle yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Guess", emoji="🧩", style=discord.ButtonStyle.primary)
    async def guess_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(PuzzleModal(self))

    @discord.ui.button(label="Skip turn", emoji="⏭️", style=discord.ButtonStyle.secondary)
    async def skip_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.turn(interaction, None)

    async def turn(self, interaction: discord.Interaction, guess: str | None):
        """Use up one turn. `guess` is None for a skip."""
        await interaction.response.defer()
        won = False
        is_new = False
        note = ""
        stale = False
        async with user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            current = read_puzzle_state(player.extra_data)
            if (
                current is None
                or current[0]["status"] != "active"
                or current[0]["club_id"] != self.state["club_id"]
                or current[1] != self.started
                or current[0]["tries"] != self.state["tries"]
            ):
                stale = True
            else:
                state = dict(current[0])
                tries = state["tries"]
                answer = normalise(guess) if guess else ""
                if answer and answer in self.answers:
                    won = True
                    state["status"] = "won"
                    state["won_try"] = tries + 1
                    state["tries"] = tries + 1
                    try:
                        is_new = await record_find(player, self.club, source="puzzle")
                    except Exception:
                        log.exception("Could not save the puzzle club")
                    if settings.currency_name:
                        await player.add_money(PUZZLE_REWARDS[tries])
                else:
                    state["tries"] = tries + 1
                    note = "⏭️ You skipped that turn." if guess is None else "❌ That's not it."
                    if state["tries"] >= PUZZLE_TRIES:
                        state["status"] = "lost"
                        if settings.currency_name and PUZZLE_LOSS_COINS:
                            await player.add_money(PUZZLE_LOSS_COINS)
                data = dict(player.extra_data or {})
                data[PUZZLE_KEY] = state
                player.extra_data = data
                await player.asave(update_fields=["extra_data"])
                self.state = state
        if stale:
            for child in self.children:
                child.disabled = True
            self.stop()
            try:
                await interaction.edit_original_response(view=self)
            except discord.HTTPException:
                pass
            await interaction.followup.send("That puzzle is out of date. Run /club puzzle again.", ephemeral=True)
            return

        finished = self.state["status"] != "active"
        image = await asyncio.to_thread(
            render_puzzle, self.data, self.state["order"], PUZZLE_REVEAL[min(self.state["tries"], len(PUZZLE_REVEAL) - 1)], finished
        )
        filename = f"puzzle_{self.state['tries']}.png"
        embed = puzzle_embed(self.club, self.state, self.started, note, is_new)
        embed.set_image(url=f"attachment://{filename}")
        if finished:
            self.stop()
        await interaction.edit_original_response(
            embed=embed, attachments=[discord.File(io.BytesIO(image), filename=filename)], view=None if finished else self
        )
        if won:
            await fire_quest(
                self.user_id,
                {"kind": "puzzle", "win": True, "try": self.state["won_try"], "xp": club_xp(bool(self.club.is_legacy))},
                interaction,
            )


def edit_distance(a: str, b: str, limit: int) -> int:
    """How many single-letter slips turn a into b. Gives up early (returning limit + 1) once it is clear it is more than `limit`."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        if min(current) > limit:
            return limit + 1
        previous = current
    return previous[-1]


def hardpuzzle_names(club: Club):
    """(whole names, single words) a hard puzzle guess can match: the name and alternative names, and their distinctive words."""
    whole = accepted_answers(club)
    words = set()
    for source in [club.name] + re.split(r"[,\n]", club.alternative_names or ""):
        for word in re.split(r"[^\w]+", source):
            token = normalise(word)
            if len(token) >= 3 and token not in HARDPUZZLE_GENERIC and not token.isdigit():
                words.add(token)
    return whole, words


def hardpuzzle_correct(guess: str, club: Club) -> bool:
    """Is this guess good enough for /club puzzle-hard? A full or alternative name, one distinctive word of the name
    (never a word like FC, Real, City or United on its own), or a close spelling of a longer name."""
    answer = normalise(guess or "")
    if len(answer) < 3:
        return False
    whole, words = hardpuzzle_names(club)
    if answer in whole or answer in words:
        return True
    for target in whole | words:
        if len(target) < 6:
            continue
        allowed = 2 if len(target) >= 11 else 1
        if edit_distance(answer, target, allowed) <= allowed:
            return True
    return False


def hardpuzzle_embed(club: Club, state: dict, started: datetime, note: str = "", is_new: bool = False) -> discord.Embed:
    ready = int((started + HARDPUZZLE_COOLDOWN).timestamp())
    status = state["status"]
    if status == "won":
        text = f"🎉 Correct! It was **{club.name}**.\n{'(New) ' if is_new else ''}The club is yours"
        text += f", plus **{coins_text(HARDPUZZLE_COINS)}**." if settings.currency_name else "."
        embed = discord.Embed(title="Hard puzzle: solved!", description=f"{text}\n\nNext hard puzzle <t:{ready}:R>", color=GREEN)
    elif status == "lost":
        text = f"❌ Not quite. It was **{club.name}**.\nNo club and no coins this time."
        embed = discord.Embed(title="Hard puzzle: failed", description=f"{text}\n\nNext hard puzzle <t:{ready}:R>", color=RED)
    else:
        lines = []
        if note:
            lines.append(note + "\n")
        lines.append("Which club is this logo?")
        lines.append(f"\n**One guess only** • {HARDPUZZLE_SQUARES} of {PUZZLE_GRID * PUZZLE_GRID} squares shown, slightly blurred")
        win = "the club + club pass XP"
        if settings.currency_name:
            win += f" + **{coins_text(HARDPUZZLE_COINS)}**"
        lines.append(f"Win: {win}")
        lines.append("-# A part of the name is enough, like one word of it.")
        lines.append(f"-# New hard puzzle <t:{ready}:R>")
        embed = discord.Embed(title="Hard puzzle", description="\n".join(lines), color=discord.Color.dark_red())
    return embed


class HardPuzzleModal(discord.ui.Modal, title="Which club is this?"):
    answer = discord.ui.TextInput(label="Club name (one word is fine)", placeholder="You only get one guess", max_length=100)

    def __init__(self, puzzle: "HardPuzzleView"):
        super().__init__()
        self.puzzle = puzzle

    async def on_submit(self, interaction: discord.Interaction):
        await self.puzzle.turn(interaction, self.answer.value)

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error in the hard puzzle guess", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("Something went wrong.", ephemeral=True)


class HardPuzzleView(discord.ui.View):
    """One player's hard puzzle: a single guess. The progress lives in the player's saved data, so it survives restarts."""

    def __init__(self, user_id: int, club: Club, data: bytes, state: dict, started: datetime):
        super().__init__(timeout=600)
        self.user_id = user_id
        self.club = club
        self.data = data
        self.state = state
        self.started = started
        self.message = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your puzzle. Run /club puzzle-hard yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Guess", emoji="🧩", style=discord.ButtonStyle.danger)
    async def guess_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(HardPuzzleModal(self))

    async def turn(self, interaction: discord.Interaction, guess: str):
        await interaction.response.defer()
        won = False
        is_new = False
        stale = False
        async with user_lock(self.user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            current = read_puzzle_state(player.extra_data, HARDPUZZLE_KEY)
            if (
                current is None
                or current[0]["status"] != "active"
                or current[0]["club_id"] != self.state["club_id"]
                or current[1] != self.started
            ):
                stale = True
            else:
                state = dict(current[0])
                state["tries"] = 1
                won = hardpuzzle_correct(guess, self.club)
                state["status"] = "won" if won else "lost"
                if won:
                    try:
                        is_new = await record_find(player, self.club, source="puzzle")
                    except Exception:
                        log.exception("Could not save the hard puzzle club")
                    if settings.currency_name:
                        await player.add_money(HARDPUZZLE_COINS)
                data = dict(player.extra_data or {})
                data[HARDPUZZLE_KEY] = state
                player.extra_data = data
                await player.asave(update_fields=["extra_data"])
                self.state = state
        if stale:
            for child in self.children:
                child.disabled = True
            self.stop()
            try:
                await interaction.edit_original_response(view=self)
            except discord.HTTPException:
                pass
            await interaction.followup.send("That puzzle is out of date. Run /club puzzle-hard again.", ephemeral=True)
            return
        image = await asyncio.to_thread(render_puzzle, self.data, self.state["order"], HARDPUZZLE_SQUARES, True)
        filename = "hardpuzzle_done.png"
        embed = hardpuzzle_embed(self.club, self.state, self.started, "", is_new)
        embed.set_image(url=f"attachment://{filename}")
        self.stop()
        await interaction.edit_original_response(
            embed=embed, attachments=[discord.File(io.BytesIO(image), filename=filename)], view=None
        )
        if won:
            await fire_quest(
                self.user_id,
                {"kind": "puzzle", "win": True, "hard": True, "try": 1, "xp": club_xp(bool(self.club.is_legacy))},
                interaction,
            )


# ---------------------------------------------------------------------------
# Lottery
# ---------------------------------------------------------------------------

def lottery_day(extra_data) -> dict:
    """How many lottery plays the player has used today (UK time): {"day", "plain", "gold", "free"}."""
    raw = (extra_data or {}).get(LOTTERY_KEY)
    state = {"day": uk_today(), "plain": 0, "gold": 0, "free": 0}
    if isinstance(raw, dict) and raw.get("day") == state["day"]:
        for key in ("plain", "gold", "free"):
            try:
                state[key] = max(0, int(raw.get(key, 0) or 0))
            except (TypeError, ValueError):
                pass
    return state


def lottery_free_left(extra_data) -> int:
    """Free daily plays left today (they never count towards the normal limit)."""
    return max(0, LOTTERY_FREE_DAILY - lottery_day(extra_data)["free"])


def lottery_reset() -> datetime:
    """When today's plays come back: the next UK midnight."""
    now = timezone.now()
    following = (now + uk_offset(now)).date() + timedelta(days=1)
    probe = datetime(following.year, following.month, following.day, 12, tzinfo=dt_timezone.utc)
    return datetime(following.year, following.month, following.day, tzinfo=dt_timezone.utc) - uk_offset(probe)


async def roll_lottery(gold: bool):
    """Fill the boxes. Returns one entry per box: (club, tier), or None for an empty box (None if there are no clubs).

    Clubs are picked and given a tier the same way as in /guess club. In the gold lottery every box has a club and
    one box is made at least shiny, so it can never be a plain club.
    """
    if gold:
        picks = list(await pick_clubs(GOLD_BOXES))
        if len(picks) < GOLD_BOXES:
            return None
        random.shuffle(picks)
        lucky = random.randrange(len(picks))
        club, tier = picks[lucky]
        if tier == "normal":
            picks[lucky] = (club, "shiny")
        return picks
    picks = await pick_clubs(1)
    if not picks:
        return None
    boxes = [None] * LOTTERY_BOXES
    boxes[random.randrange(LOTTERY_BOXES)] = picks[0]
    return boxes


def lottery_box_text(club: Club, tier: str) -> str:
    return f"**{club.name}**" + (f" {TIER_EMOJI[tier]}" if tier in TIER_EMOJI else "")


class LotteryMenuView(discord.ui.View):
    """/club lottery: choose how to pay (coins, a Lottery Ticket or a Gold Lottery Ticket), then pick a box."""

    def __init__(self, user_id: int, money: int, extra_data):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.message = None
        self.money = money
        self.inventory = get_inventory(extra_data)
        self.free_left = lottery_free_left(extra_data)
        self.sync()

    def sync(self):
        tickets = self.inventory.get("lottery_ticket", 0)
        self.free_button.label = "Free daily play" if self.free_left > 0 else "Free play used"
        self.free_button.disabled = self.free_left <= 0
        golds = self.inventory.get("gold_ticket", 0)
        self.coin_button.label = f"Play ({LOTTERY_PRICE} {settings.currency_name})"[:80]
        self.coin_button.disabled = self.money < LOTTERY_PRICE
        self.ticket_button.label = f"Use a ticket ({tickets})"
        self.ticket_button.disabled = tickets <= 0
        self.gold_button.label = f"Use a gold ticket ({golds})"
        self.gold_button.disabled = golds <= 0
        self.gold_coin_button.label = f"Gold play ({GOLD_TICKET_PRICE} {settings.currency_name})"[:80]
        self.gold_coin_button.disabled = self.money < GOLD_TICKET_PRICE

    def make_embed(self) -> discord.Embed:
        reset = int(lottery_reset().timestamp())
        lines = [
            f"Pick one of **{LOTTERY_BOXES}** boxes. One has a random club, the others are empty.",
            f"Costs **{LOTTERY_PRICE} {settings.currency_name}**, or use a 🎫 Lottery Ticket.",
            f"🎁 Everyone gets **{LOTTERY_FREE_DAILY} free play** a day. Paid and ticket plays have no limit.",
            "",
            f"🥇 **Gold lottery:** **{GOLD_TICKET_PRICE} {settings.currency_name}** or a Gold Lottery Ticket. **{GOLD_BOXES}** boxes, every box has a club "
            "and one of them is always shiny or better!",
            "",
            f"🎁 Free play: **{'ready' if self.free_left > 0 else f'used (back <t:{reset}:R>)'}**",
            f"💰 Balance: **{self.money} {settings.currency_name}**",
        ]
        embed = discord.Embed(title="🎰 Club lottery", description="\n".join(lines), color=GOLD)
        embed.set_footer(text="The club you open goes straight into your collection.")
        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your lottery. Run /club lottery yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    async def start(self, interaction: discord.Interaction, mode: str):
        boxes = LotteryBoxView(interaction.user, mode)
        await interaction.response.edit_message(embed=boxes.make_embed(), view=boxes)
        boxes.message = interaction.message

    @discord.ui.button(label="Free daily play", emoji="🎁", style=discord.ButtonStyle.success, row=0)
    async def free_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.start(interaction, "free")

    @discord.ui.button(label="Play", emoji="🎰", style=discord.ButtonStyle.success, row=0)
    async def coin_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.start(interaction, "coins")

    @discord.ui.button(label="Gold play", emoji="🥇", style=discord.ButtonStyle.success, row=0)
    async def gold_coin_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.start(interaction, "goldcoins")

    @discord.ui.button(label="Use a ticket", emoji="🎫", style=discord.ButtonStyle.primary, row=0)
    async def ticket_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.start(interaction, "ticket")

    @discord.ui.button(label="Use a gold ticket", emoji="🥇", style=discord.ButtonStyle.primary, row=0)
    async def gold_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.start(interaction, "gold")


class LotteryBoxView(discord.ui.View):
    """The boxes. You are only charged when you open one."""

    def __init__(self, user, mode: str):
        super().__init__(timeout=120)
        self.user = user
        self.mode = mode  # "coins", "ticket", "free" (the free daily play), "gold" (a Gold Lottery Ticket) or "goldcoins" (a gold play paid in coins)
        self.gold = mode in ("gold", "goldcoins")
        self.count = GOLD_BOXES if self.gold else LOTTERY_BOXES
        self.message = None
        self.done = False
        for index in range(self.count):
            button = discord.ui.Button(label=f"Box {index + 1}", emoji="📦", style=discord.ButtonStyle.primary, row=0)
            button.callback = self.make_callback(index)
            self.add_item(button)

    def make_callback(self, index: int):
        async def callback(interaction: discord.Interaction):
            await self.pick(interaction, index)

        return callback

    def pay_text(self) -> str:
        if self.mode == "gold":
            return "a 🥇 Gold Lottery Ticket"
        if self.mode == "ticket":
            return "a 🎫 Lottery Ticket"
        if self.mode == "free":
            return "your 🎁 free daily play"
        if self.mode == "goldcoins":
            return f"{GOLD_TICKET_PRICE} {settings.currency_name}"
        return f"{LOTTERY_PRICE} {settings.currency_name}"

    def make_embed(self) -> discord.Embed:
        if self.gold:
            text = f"Pick a box! Every box has a club and one of them is always shiny or better.\nPaying with {self.pay_text()}."
            title = "🥇 Gold lottery"
        else:
            text = f"Pick a box! One has a club, the other {self.count - 1} are empty.\nPaying with {self.pay_text()}."
            title = "🎰 Club lottery"
        text += "\nYou're only charged when you open a box."
        return discord.Embed(title=title, description=text, color=GOLD)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("This isn't your lottery. Run /club lottery yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        if self.done:
            return
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Back", emoji="↩️", style=discord.ButtonStyle.secondary, row=1)
    async def back_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.done = True
        self.stop()
        player, _ = await Player.objects.aget_or_create(discord_id=self.user.id)
        menu = LotteryMenuView(self.user.id, player.money, player.extra_data)
        await interaction.response.edit_message(embed=menu.make_embed(), view=menu)
        menu.message = interaction.message

    async def pick(self, interaction: discord.Interaction, index: int):
        if self.done:
            await interaction.response.send_message("You already opened a box.", ephemeral=True)
            return
        error = None
        boxes = None
        data = None
        is_new = False
        async with user_lock(self.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=self.user.id)
            extra = dict(player.extra_data or {})
            state = lottery_day(extra)
            inventory = get_inventory(extra)
            key = "gold_ticket" if self.mode == "gold" else "lottery_ticket"
            price = GOLD_TICKET_PRICE if self.mode == "goldcoins" else LOTTERY_PRICE
            if self.mode == "free" and lottery_free_left(extra) <= 0:
                error = f"You've already used your free play today. It's back <t:{int(lottery_reset().timestamp())}:R>."
            elif self.mode in ("ticket", "gold") and not inventory.get(key):
                error = "You don't have one of those tickets."
            elif self.mode in ("coins", "goldcoins") and player.money < price:
                error = f"That costs {price} {settings.currency_name}, and you have {player.money}."
            if error is None:
                boxes = await roll_lottery(self.gold)
                if boxes is None:
                    error = "There aren't enough clubs for the lottery yet."
            if error is None:
                paid = saved = False
                try:
                    if self.mode in ("coins", "goldcoins"):
                        await player.remove_money(price)
                        paid = True
                    elif self.mode != "free":
                        inventory[key] -= 1
                    state["free" if self.mode == "free" else "gold" if self.gold else "plain"] += 1
                    extra[LOTTERY_KEY] = state
                    extra[INVENTORY_KEY] = inventory
                    player.extra_data = extra
                    await player.asave(update_fields=["extra_data"])
                    saved = True
                    picked = boxes[index]
                    if picked is not None:
                        club, tier = picked
                        data = await asyncio.to_thread(read_image, club)
                        is_new = await record_find(player, club, tier, source="lottery")
                except Exception:
                    log.exception("The lottery failed")
                    boxes = None
                    error = "Something went wrong, so you weren't charged."
                    try:
                        if paid:
                            await player.add_money(price)
                        if saved:
                            fresh = dict(player.extra_data or {})
                            fresh_inventory = get_inventory(fresh)
                            if self.mode in ("ticket", "gold"):
                                fresh_inventory[key] = fresh_inventory.get(key, 0) + 1
                            fresh_state = lottery_day(fresh)
                            counter = "free" if self.mode == "free" else "gold" if self.gold else "plain"
                            fresh_state[counter] = max(0, fresh_state[counter] - 1)
                            fresh[LOTTERY_KEY] = fresh_state
                            fresh[INVENTORY_KEY] = fresh_inventory
                            player.extra_data = fresh
                            await player.asave(update_fields=["extra_data"])
                    except Exception:
                        log.exception("Could not refund a lottery play")
        if error is not None:
            await interaction.response.send_message(error, ephemeral=True)
            return

        self.done = True
        self.stop()
        picked = boxes[index]
        lines = []
        for number, box in enumerate(boxes):
            mark = " ◀ your pick" if number == index else ""
            content = "empty" if box is None else lottery_box_text(*box)
            lines.append(f"{'📦' if box is None else '🎁'} Box {number + 1}: {content}{mark}")
        title = "🥇 Gold lottery" if self.gold else "🎰 Club lottery"
        if picked is None:
            summary = discord.Embed(title=title, description="\n".join(lines) + "\n\n📦 Your box was empty. Better luck next time!", color=RED)
        else:
            club, tier = picked
            summary = discord.Embed(
                title=title,
                description="\n".join(lines) + f"\n\n🎉 You got {lottery_box_text(club, tier)} {'(New)' if is_new else '(Duplicate)'}!",
                color=TIER_COLOR.get(tier, GREEN),
            )
        again = LotteryAgainView(self.user.id, self.mode, player.money, player.extra_data)
        await interaction.response.edit_message(embed=summary, view=again)
        again.message = interaction.message

        if picked is None:
            others = next((box for box in boxes if box is not None), None)
            text = f"{self.user.mention} opened box {index + 1} of the lottery... and it was **empty**!"
            if others is not None:
                text += f"\nThe club was in box {boxes.index(others) + 1}: {lottery_box_text(*others)}."
            await interaction.followup.send(text, allowed_mentions=discord.AllowedMentions(users=[self.user]))
        else:
            club, tier = picked
            try:
                image = await asyncio.to_thread(build_spawn_image, data, moon_kind(club, tier), tier)
                filename = "club.png"
                result = discord.Embed(
                    title="🥇 Gold lottery winner!" if self.gold else "🎰 Lottery winner!",
                    description=(
                        f"{self.user.mention} opened box {index + 1} and got {lottery_box_text(club, tier)} "
                        f"{'(New)' if is_new else '(Duplicate)'}!"
                    ),
                    color=TIER_COLOR.get(tier, GOLD),
                )
                if tier in TIER_NAME:
                    result.description = f"{TIER_EMOJI[tier]} **{TIER_NAME[tier]} club!**\n" + result.description
                result.set_image(url=f"attachment://{filename}")
                await interaction.followup.send(embed=result, file=discord.File(io.BytesIO(image), filename=filename))
            except Exception:
                log.exception("Could not send the lottery result")
                await interaction.followup.send(f"{self.user.mention} got {lottery_box_text(club, tier)}!")
        if self.mode in ("coins", "goldcoins"):  # paying the lottery price is the same as buying a ticket and using it
            await fire_quest(self.user.id, {"kind": "buy_ticket", "gold": self.mode == "goldcoins", "n": 1}, interaction)
        if picked is not None:
            await fire_quest(self.user.id, {"kind": "pack_open"}, interaction)  # so frames that need clubs are checked


class LotteryAgainView(discord.ui.View):
    """The buttons under a lottery result: play again with the same payment (in the same message), or go back to the menu."""

    def __init__(self, user_id: int, mode: str, money: int, extra_data):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.mode = mode
        self.message = None
        inventory = get_inventory(extra_data)
        if mode == "coins":
            label, ok = f"Play again ({LOTTERY_PRICE} {settings.currency_name})", money >= LOTTERY_PRICE
        elif mode == "goldcoins":
            label, ok = f"Play again ({GOLD_TICKET_PRICE} {settings.currency_name})", money >= GOLD_TICKET_PRICE
        elif mode == "ticket":
            label, ok = f"Play again ({inventory.get('lottery_ticket', 0)} 🎫 left)", inventory.get("lottery_ticket", 0) > 0
        elif mode == "gold":
            label, ok = f"Play again ({inventory.get('gold_ticket', 0)} 🥇 left)", inventory.get("gold_ticket", 0) > 0
        else:  # the free daily play can only be used once
            label, ok = "", False
        if mode != "free":
            self.again_button.label = label[:80]
            self.again_button.disabled = not ok
        else:
            self.remove_item(self.again_button)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your lottery. Run /club lottery yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Play again", emoji="🎰", style=discord.ButtonStyle.success, row=0)
    async def again_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        boxes = LotteryBoxView(interaction.user, self.mode)
        await interaction.response.edit_message(embed=boxes.make_embed(), view=boxes)
        boxes.message = interaction.message

    @discord.ui.button(label="Menu", emoji="↩️", style=discord.ButtonStyle.secondary, row=0)
    async def menu_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
        menu = LotteryMenuView(self.user_id, player.money, player.extra_data)
        await interaction.response.edit_message(embed=menu.make_embed(), view=menu)
        menu.message = interaction.message


class ResetView(discord.ui.View):
    def __init__(self, admin_id: int, target: discord.abc.User):
        super().__init__(timeout=45)
        self.admin_id = admin_id
        self.target = target

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.admin_id:
            await interaction.response.send_message("This isn't your command.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Wipe progress", style=discord.ButtonStyle.danger)
    async def confirm_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        if not await is_admin(interaction):
            await interaction.response.edit_message(content="Only admins can do this.", view=None)
            return
        await interaction.response.defer()
        target = self.target
        async with user_lock(target.id):
            player, _ = await Player.objects.aget_or_create(discord_id=target.id)
            rows = ClubOwnership.objects.filter(player=player)
            totals = await rows.aaggregate(clubs=Count("id"), copies=Sum("count"))
            clubs = totals["clubs"] or 0
            copies = totals["copies"] or 0
            if not clubs:
                await interaction.edit_original_response(content="That player has no clubs to wipe.", view=None)
                return
            await rows.adelete()

            data = dict(player.extra_data or {})
            data.pop(FAVOURITES_KEY, None)
            if data.get(FRAME_KEY) in OWNERSHIP_FRAMES:
                data.pop(FRAME_KEY, None)
            if isinstance(data.get(QSTATS_KEY), dict):
                data[QSTATS_KEY] = {k: v for k, v in data[QSTATS_KEY].items() if k != "kept_frames"}  # a reset also wipes the frames you kept
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])

            coins = copies * RESET_COINS_PER_COPY
            if settings.currency_name and coins:
                await player.add_money(coins)

        await interaction.edit_original_response(content="Done.", view=None)
        text = f"🧹 {target.mention}'s club progress was reset by {interaction.user.mention}.\n"
        text += f"Wiped **{clubs}** clubs ({copies} copies)."
        if settings.currency_name and coins:
            text += f" They got **{coins}** {settings.currency_name} back."
        await interaction.followup.send(text)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="Cancelled.", view=None)


class Scudettini(commands.GroupCog, name="earncoins"):
    """Currency commands."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command()
    async def daily(self, interaction: discord.Interaction):
        """Claim your free daily reward."""
        if not settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return

        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            data = dict(player.extra_data or {})
            now = timezone.now()

            last = None
            if data.get(DAILY_KEY):
                try:
                    last = datetime.fromisoformat(data[DAILY_KEY])
                except ValueError:
                    last = None

            if last is not None and now - last < DAILY_COOLDOWN:
                ready = int((last + DAILY_COOLDOWN).timestamp())
                await interaction.response.send_message(
                    f"You already claimed your daily reward. Come back <t:{ready}:R>.",
                    ephemeral=True,
                )
                return

            previous = data.get(STREAK_KEY, 0)
            if not isinstance(previous, int):
                previous = 0
            revived = False
            if last is not None and now - last < STREAK_GRACE:
                streak = previous + 1
            else:
                streak = 1
                inventory = get_inventory(data)
                if last is not None and previous >= 2 and inventory.get("streak_revive"):
                    # the token saves the streak however long you were away: the missed days just don't count
                    inventory["streak_revive"] -= 1
                    data[INVENTORY_KEY] = inventory
                    streak = previous + 1
                    revived = True

            bonus = streak_bonus(streak)
            reward = random.randint(DAILY_MIN, DAILY_MAX) + bonus

            data[DAILY_KEY] = now.isoformat()
            data[STREAK_KEY] = streak
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])
            await player.add_money(reward)

        text = (
            f"🎁 You claimed your daily reward: **{reward:,}** {settings.currency_name}!\n"
            f"🔥 Streak: **{streak} day{'s' if streak != 1 else ''}** (+{bonus:,} bonus {settings.currency_name} included)\n"
            f"Come back <t:{int((now + DAILY_COOLDOWN).timestamp())}:R> for the next one."
        )
        if revived:
            text += (
                f"\n❤️‍🔥 You missed a day, but your **Streak Revive Token** saved your **{streak - 1}-day** streak "
                f"(the token is now used up). You can buy another in /{CLUB_GROUP} shop."
            )
        await interaction.response.send_message(text)
        await fire_quest(interaction.user.id, {"kind": "daily", "streak": streak}, interaction)

    @app_commands.command()
    async def weekly(self, interaction: discord.Interaction):
        """Claim your free weekly reward: 1,000 to 2,000 coins, once every 7 days."""
        if not settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return

        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            data = dict(player.extra_data or {})
            now = timezone.now()
            last = None
            if data.get(WEEKLY_KEY):
                try:
                    last = datetime.fromisoformat(data[WEEKLY_KEY])
                except ValueError:
                    last = None
            if last is not None and now - last < WEEKLY_COOLDOWN:
                ready = int((last + WEEKLY_COOLDOWN).timestamp())
                await interaction.response.send_message(
                    f"You already claimed your weekly reward. Come back <t:{ready}:R>.",
                    ephemeral=True,
                )
                return
            reward = random.randint(WEEKLY_MIN, WEEKLY_MAX)
            data[WEEKLY_KEY] = now.isoformat()
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])
            await player.add_money(reward)
        await interaction.response.send_message(
            f"🎁 You claimed your weekly reward: **{reward:,}** {settings.currency_name}!\n"
            f"Come back <t:{int((now + WEEKLY_COOLDOWN).timestamp())}:R> for the next one."
        )

    @app_commands.command(name="club")
    @app_commands.describe(club="One of your clubs", version="Which version earns (if empty: your best version of it)")
    @app_commands.choices(
        version=[app_commands.Choice(name="Best version I own", value="best")]
        + [app_commands.Choice(name=("Normal" if t == "normal" else TIER_NAME[t]), value=t) for t in ("normal", "shiny", "prismatic", "cosmic", "eclipse", "supernova")]
    )
    async def income_club(self, interaction: discord.Interaction, club: str, version: Optional[app_commands.Choice[str]] = None):
        """Pick the club that earns you coins every hour, even while you are away."""
        await load_sibling("income").equip(interaction, club, version.value if version else "best")

    @income_club.autocomplete("club")
    async def income_club_autocomplete(self, interaction: discord.Interaction, current: str):
        return await load_sibling("income").club_choices(interaction, current)

    @app_commands.command(name="income")
    async def income_show(self, interaction: discord.Interaction):
        """See what your income club has earned and claim it."""
        await load_sibling("income").show(interaction)

    @app_commands.command(name="admin")
    @app_commands.describe(
        normal="Coins per hour of a normal club",
        shiny="Coins per hour of a shiny club",
        prismatic="Coins per hour of a prismatic club",
        cosmic="Coins per hour of a cosmic club",
        eclipse="Coins per hour of an eclipse club",
        supernova="Coins per hour of a supernova club",
        bonus="Extra coins per hour for a legacy or secret club",
        cap="Most coins that can be stored before claiming",
        wait_hours="Hours a player must wait before changing their income club",
        enabled="Turn club income on or off",
    )
    async def income_admin(
        self,
        interaction: discord.Interaction,
        normal: Optional[app_commands.Range[int, 0, 1000000]] = None,
        shiny: Optional[app_commands.Range[int, 0, 1000000]] = None,
        prismatic: Optional[app_commands.Range[int, 0, 1000000]] = None,
        cosmic: Optional[app_commands.Range[int, 0, 1000000]] = None,
        eclipse: Optional[app_commands.Range[int, 0, 1000000]] = None,
        supernova: Optional[app_commands.Range[int, 0, 1000000]] = None,
        bonus: Optional[app_commands.Range[int, 0, 1000000]] = None,
        cap: Optional[app_commands.Range[int, 1, 100000000]] = None,
        wait_hours: Optional[app_commands.Range[int, 0, 720]] = None,
        enabled: Optional[bool] = None,
    ):
        """Admins: see or change the club income settings (leave everything empty to just see them)."""
        values = {
            "rate_normal": normal, "rate_shiny": shiny, "rate_prismatic": prismatic, "rate_cosmic": cosmic,
            "rate_eclipse": eclipse, "rate_supernova": supernova, "bonus": bonus, "cap": cap, "cooldown": wait_hours, "enabled": enabled,
        }
        await load_sibling("income").admin(interaction, values)


# ---------------------------------------------------------------------------
# /club inventory, /club leaderboards and /adminclub itemgive
# ---------------------------------------------------------------------------

GIVE_NOT_STORED = ("family_fragment", "xp_boost", "redcard_run", "redcard_extreme")  # shop items that are used the moment they're bought, so they never sit in an inventory
GIVE_ITEMS = tuple(key for key, item in SHOP_ITEMS.items() if key not in GIVE_NOT_STORED and not item.get("instant"))
# what /adminclub itemgive and the club pass can hand out: every item of both shops that is kept in the inventory (never clubs). A new shop item shows up here
# by itself; only an item that is used straight away needs adding to GIVE_NOT_STORED. /adminclub itemgive uses autocomplete (a choice list stops at 25).
GIVE_MAX = 100  # most items one /adminclub itemgive can give
INVENTORY_NOTES = {
    "lottery_ticket": "use it with the menu below",
    "gold_ticket": "use it with the menu below",
    "rc_ticket": "use it with the menu below",
    "rc_extreme_ticket": "use it with the menu below",
    "quest_reroll": f"use it in /{QUESTS_GROUP} weekly",
    "streak_revive": "used automatically when you would lose your streak",
    "spotlight_token": f"use it in /{CLUB_GROUP} shop",
    "attack_chest": "use it with the menu below",
    "shard_box": "use it with the menu below",
    "attack_box": "use it with the menu below",
    "attack_chest_plus": "use it with the menu below",
    "attack_chest_ultra": "use it with the menu below",
    "blood_chest": "use it with the menu below",
    "attack_token": "use it with the menu below",
    "hp_token": "use it with the menu below",
    "odyssey_charm": "use it with the menu below",
    "charm_slot": "use it with the menu below",
    "arena_skin": "use it with the menu below",
    "cooldown_token": "use it with the menu below",
    "income_token": "use it with the menu below",
}


USE_ITEMS = ("club_pack", "legacy_pack", "shiny_pack", "prismatic_pack", "cosmic_pack", "lottery_ticket", "gold_ticket", "rc_ticket", "rc_extreme_ticket", "attack_box", "attack_chest", "shard_box", "attack_chest_plus", "attack_chest_ultra", "blood_chest", "attack_token", "hp_token", "odyssey_charm", "charm_slot", "arena_skin", "cooldown_token", "income_token")  # in the "Use an item" menu
DERBY_USE_ITEMS = ("attack_box", "attack_chest", "attack_chest_plus", "attack_chest_ultra", "blood_chest", "shard_box", "attack_token", "hp_token", "odyssey_charm", "charm_slot", "arena_skin")  # opened by the Derby Clash file
USE_ITEM_TEXT = {
    "club_pack": "Open it: you get a random club",
    "legacy_pack": "Open it: you get a legacy club",
    "shiny_pack": "Open it: you get a shiny club",
    "prismatic_pack": "Open it: you get a prismatic club",
    "cosmic_pack": "Open it: you get a cosmic club",
    "lottery_ticket": "Play the normal lottery for free",
    "gold_ticket": "Play the gold lottery for free",
    "rc_ticket": "Start a Red Card Run now (no cooldown)",
    "rc_extreme_ticket": "Start an EXTREME Red Card Run now",
    "attack_box": "Open it: choose 1 of 3 legendary attacks",
    "attack_chest": "Open it: you get a random attack",
    "shard_box": "Open it: you get a manager shard",
    "attack_chest_plus": "Open it: a rare, legendary or ultimate attack",
    "attack_chest_ultra": "Open it: a legendary or ultimate attack",
    "blood_chest": "Open it: a sangue attack (for /sangue play)",
    "attack_token": "Choose an attack: +10 to the active club, +5 to the bench",
    "hp_token": "Choose a club: +25 HP for good",
    "odyssey_charm": "Open it: a random Odyssey Charm",
    "charm_slot": "Use it: equip 2 Odyssey charms",
    "arena_skin": "Open it: a random arena skin",
    "cooldown_token": "End one cooldown right now",
    "income_token": "Use it: +250 coins an hour on your income club",
}


def inventory_items_embed(extra_data, money: int) -> discord.Embed:
    """The Items page of /club inventory."""
    inventory = get_inventory(extra_data)
    lines = []
    for key, item in SHOP_ITEMS.items():
        count = inventory.get(key, 0)
        if not count or key not in GIVE_ITEMS:
            continue
        if item.get("once"):
            lines.append(f"{item['emoji']} **{item['name']}** - yours forever")
        else:
            note = INVENTORY_NOTES.get(key)
            lines.append(f"{item['emoji']} **{item['name']}** x{count}" + (f" ({note})" if note else ""))
    text = "\n".join(lines) if lines else "Nothing stored yet. Packs, tickets and tokens you buy or win show up here."
    text += f"\n\n🎰 Lottery free play: **{'ready' if lottery_free_left(extra_data) > 0 else 'used'}**"
    if settings.currency_name:
        text += f"\n💰 Balance: **{money} {settings.currency_name}**"
    embed = discord.Embed(title="🎒 Your inventory", description=text, color=GOLD)
    embed.set_footer(text=f"Buy more in /{CLUB_GROUP} shop. Packs you open and runs you start are shown to everyone.")
    return embed


# The "Your clubs" page of /club inventory: one list for everything, plus a separate list for each kind of club.
YOUR_CLUBS_FILTERS = (
    ("all", "All clubs", "🏆", "Your most caught clubs"),
    ("legacy", "Legacy clubs", "⭐", "The legacy clubs you have"),
    ("shiny", "Shiny clubs", "💎", "The clubs you have as shiny"),
    ("prismatic", "Prismatic clubs", "🌈", "The clubs you have as prismatic"),
    ("cosmic", "Cosmic clubs", "🌌", "The clubs you have as cosmic"),
    ("darkvoid", "Dark Void clubs", "⛓️", "The clubs you have as Dark Void"),
    ("eclipse", "Eclipse clubs", "🌑", "The clubs you have as eclipse"),
    ("supernova", "Supernova clubs", "🔮", "The clubs you have as supernova"),
)
YOUR_CLUBS_SHOWN = 10
YOUR_CLUBS_SHOWN_FILTERED = 20


async def top_clubs_embed(user_id: int, kind: str = "all") -> discord.Embed:
    """The Your clubs page of /club inventory: your most caught clubs, or only your legacy / shiny / prismatic / cosmic / eclipse ones."""
    player, _ = await Player.objects.aget_or_create(discord_id=user_id)
    owned = ClubOwnership.objects.filter(player=player, club__enabled=True)
    label = {key: (name, emoji) for key, name, emoji, _ in YOUR_CLUBS_FILTERS}
    if kind not in label:
        kind = "all"
    word, emoji = label[kind]
    if kind == "legacy":
        owned = owned.filter(club__is_legacy=True)
        order = ("-count", "club__name")
    elif kind != "all":
        owned = owned.filter(**{f"{kind}_count__gt": 0})
        order = (f"-{kind}_count", "-count", "club__name")
    else:
        order = ("-count", "club__name")
    shown = YOUR_CLUBS_SHOWN if kind == "all" else YOUR_CLUBS_SHOWN_FILTERED
    rows = [row async for row in owned.select_related("club").order_by(*order)[:shown]]
    if not rows:
        text = "You haven't found any clubs yet." if kind == "all" else f"You don't have any {word.lower()} yet."
        return discord.Embed(title=f"{emoji} Your {word.lower()}" if kind != "all" else "🏆 Your top clubs", description=text, color=GOLD)
    lines = []
    for index, row in enumerate(rows):
        marker = BOARD_MEDALS[index] if index < 3 else f"**{index + 1}.**"
        star = (f"{LEGACY_MARK} " if row.club.is_legacy and kind != "legacy" else "") + (f"{SECRET_MARK} " if row.club.is_secret else "")
        if kind in ("all", "legacy"):
            extras = tier_counts_text(row.shiny_count, row.prismatic_count, row.cosmic_count, row.eclipse_count, row.supernova_count, row.darkvoid_count)
            extras = f" ({extras})" if extras else ""
            lines.append(f"{marker} {star}{row.club.name} - x{row.count}{extras}")
        else:
            amount = getattr(row, f"{kind}_count")
            total = f" (x{row.count} copies in total)" if row.count != amount else ""
            lines.append(f"{marker} {star}{row.club.name} - x{amount} {emoji}{total}")
    if kind == "all":
        title, footer = f"🏆 Your top {YOUR_CLUBS_SHOWN} most caught clubs", f"{await owned.acount()} different clubs found"
    else:
        found = await owned.acount()
        title = f"{emoji} Your {word.lower()}"
        footer = f"{found} {word.lower()} found" + (f" - showing your top {shown}" if found > shown else "")
    embed = discord.Embed(title=title, description="\n".join(lines), color=GOLD)
    embed.set_footer(text=footer)
    return embed


class InventoryView(discord.ui.View):
    """/club inventory: everything you have stored (open packs, play tickets) and a page with your most caught clubs."""

    def __init__(self, user_id: int, money: int, extra_data):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.money = money
        self.extra_data = extra_data
        self.page = "items"
        self.top_filter = "all"
        self.origin: discord.Interaction | None = None
        self.sync()

    def usable_items(self) -> list[tuple[str, int, str]]:
        """What you can use from here: (item key, how many you have, a note when it can't be used right now). Only items you own."""
        inventory = get_inventory(self.extra_data)
        rows = []
        for key in USE_ITEMS:
            have = inventory.get(key, 0)
            if have <= 0:
                continue
            note = ""
            rows.append((key, have, note))
        return rows

    def sync(self):
        self.items_button.disabled = self.page == "items"
        self.top_button.disabled = self.page == "top"
        self.clear_items()
        if self.page == "items":
            usable = self.usable_items()
            if usable:
                self.use_select.disabled = False
                self.use_select.placeholder = "Use an item"
                self.use_select.options = [
                    discord.SelectOption(
                        label=f"{SHOP_ITEMS[key]['name']} ({have})"[:100],
                        value=key,
                        emoji=SHOP_ITEMS[key]["emoji"],
                        description=(note or USE_ITEM_TEXT.get(key, ""))[:100] or None,
                    )
                    for key, have, note in usable
                ]
            else:  # nothing to use: a greyed-out menu so you can see why
                self.use_select.disabled = True
                self.use_select.placeholder = "Nothing to use yet - buy items in /club shop"
                self.use_select.options = [discord.SelectOption(label="Nothing to use", value="none")]
            self.use_select.row = 0
            self.add_item(self.use_select)
        else:
            self.kind_select.options = [
                discord.SelectOption(label=name, value=key, emoji=emoji, description=text, default=key == self.top_filter)
                for key, name, emoji, text in YOUR_CLUBS_FILTERS
            ]
            self.kind_select.row = 0  # sits at the top of the page (row 3 only while the view is first built)
            self.add_item(self.kind_select)
        self.add_item(self.items_button)
        self.add_item(self.top_button)

    async def make_embed(self) -> discord.Embed:
        if self.page == "top":
            return await top_clubs_embed(self.user_id, self.top_filter)
        return inventory_items_embed(self.extra_data, self.money)

    async def reload(self):
        player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
        self.extra_data = player.extra_data
        self.money = player.money

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your inventory. Run the command yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.origin is not None:
            try:
                await self.origin.edit_original_response(view=self)
            except discord.HTTPException:
                pass

    async def open_pack(self, interaction: discord.Interaction, key: str):
        player, found = await take_stored_item(self.user_id, key)
        if not found:
            self.extra_data, self.money = player.extra_data, player.money
            self.sync()
            await interaction.response.edit_message(embed=await self.make_embed(), view=self)
            await interaction.followup.send("You don't have one of those to open.", ephemeral=True)
            return
        await interaction.response.defer()
        try:
            embed, file = await open_stored_pack(player, key)
        except Exception:
            log.exception("Could not open a stored pack")
            await return_stored_item(self.user_id, key)
            await self.reload()
            self.sync()
            await interaction.edit_original_response(embed=await self.make_embed(), view=self)
            await interaction.followup.send("Something went wrong opening that pack, so it's back in your inventory.", ephemeral=True)
            return
        await self.reload()
        self.sync()
        await interaction.edit_original_response(embed=await self.make_embed(), view=self)
        await interaction.followup.send(content=interaction.user.mention, embed=embed, file=file, ephemeral=False)
        await fire_quest(self.user_id, {"kind": "pack_open"}, interaction)

    async def use_ticket(self, interaction: discord.Interaction, mode: str):
        boxes = LotteryBoxView(interaction.user, mode)
        self.stop()
        await interaction.response.edit_message(embed=boxes.make_embed(), view=boxes)
        boxes.message = interaction.message

    async def switch(self, interaction: discord.Interaction, page: str):
        self.page = page
        await interaction.response.defer()
        await self.reload()
        self.sync()
        await interaction.edit_original_response(embed=await self.make_embed(), view=self)

    @discord.ui.select(placeholder="Use an item", options=[discord.SelectOption(label="-", value="none")], row=0)
    async def use_select(self, interaction: discord.Interaction, select: discord.ui.Select):
        """One menu for everything you can use: open a pack, play the lottery, start a Red Card Run."""
        key = select.values[0]
        if key in STORED_PACKS:
            await self.open_pack(interaction, key)
            return
        inventory = get_inventory(self.extra_data)
        if key not in USE_ITEMS or not inventory.get(key):
            await self.reload()
            self.sync()
            await interaction.response.edit_message(embed=await self.make_embed(), view=self)
            await interaction.followup.send("You don't have one of those to use.", ephemeral=True)
            return
        if key in DERBY_USE_ITEMS:
            await load_sibling("derby").open_item(interaction, self, key)
            return
        if key == "cooldown_token":
            await load_sibling("cooldowns").use_token(interaction, self)
            return
        if key == "income_token":
            await load_sibling("income").use_token(interaction, self)
            return
        if key == "lottery_ticket":
            await self.use_ticket(interaction, "ticket")
        elif key == "gold_ticket":
            await self.use_ticket(interaction, "gold")
        elif key in RC_TICKET_KEYS.values():
            mode = SHOP_ITEMS[key]["run_mode"]

            async def refresh():  # show the inventory without the ticket, then the run follows as a new message
                await self.reload()
                self.sync()
                await interaction.response.edit_message(embed=await self.make_embed(), view=self)

            ok = await use_run_ticket(interaction, mode, before_start=refresh)
            if not ok and interaction.response.is_done():
                await self.reload()
                self.sync()
                try:
                    await interaction.edit_original_response(embed=await self.make_embed(), view=self)
                except discord.HTTPException:
                    pass

    @discord.ui.button(label="Items", emoji="🎒", style=discord.ButtonStyle.secondary, row=2)
    async def items_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.switch(interaction, "items")

    @discord.ui.button(label="Your clubs", emoji="🏆", style=discord.ButtonStyle.secondary, row=2)
    async def top_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.switch(interaction, "top")

    @discord.ui.select(placeholder="Which clubs?", options=[discord.SelectOption(label="-", value="all")], row=3)
    async def kind_select(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.top_filter = select.values[0] if select.values[0] in {key for key, *_ in YOUR_CLUBS_FILTERS} else "all"
        await self.switch(interaction, "top")


CLUB_BOARD_PAGES = (
    ("total", "Total clubs", "🏆", "Every copy of every club"),
    ("kinds", "Different clubs", "🗂️", "How many different clubs each player has"),
    ("normal", "Normal clubs", "⚽", "Copies that aren't Shiny, Prismatic, Cosmic, Dark Void, Eclipse or Supernova"),
    ("legacy", "Legacy clubs", "⭐", "Copies of legacy clubs"),
    ("shiny", "Shiny clubs", "💎", "Shiny copies"),
    ("prismatic", "Prismatic clubs", "🌈", "Prismatic copies"),
    ("cosmic", "Cosmic clubs", "🌌", "Cosmic copies"),
    ("darkvoid", "Dark Void clubs", "⛓️", "Dark Void copies"),
    ("eclipse", "Eclipse clubs", "🌑", "Eclipse copies"),
    ("supernova", "Supernova clubs", "🔮", "Supernova copies"),
    ("fragments", "League fragments", "🧩", "Logo fragments owned across every league"),
    ("scouting", "Scouting missions", "🔭", "Missions finished with /club scout (Normal, Gold or Interstellar, failed ones count too)"),
    ("quickmatch", "Quick match wins", "⚔️", "Quick matches won with /club quickmatch, in any mode (draws don't count)"),
    ("auctions", "Auctions won", "💰", "Auctions won as the buyer with /auction, the weekly bot auction included"),
    ("redcard", "Red Card cash-outs", "🟥", "Red Card Runs cashed out with /redcard, in both modes"),
    ("found", "Clubs found", "📦", "Clubs found with /find club (any rarity, bombs lose them)"),
)
CLUB_BOARD_CACHE_SECONDS = 60
_club_board_cache: dict = {"at": 0.0, "boards": None}


def club_board_values(row: dict) -> dict[str, int]:
    """One player's number for every leaderboard page, from their summed ownership rows."""
    total = board_int(row.get("total"))
    shiny, prismatic, cosmic = board_int(row.get("shiny")), board_int(row.get("prismatic")), board_int(row.get("cosmic"))
    eclipse = board_int(row.get("eclipse"))
    supernova = board_int(row.get("supernova"))
    darkvoid = board_int(row.get("darkvoid"))
    return {
        "total": total,
        "kinds": board_int(row.get("kinds")),
        "normal": max(0, total - shiny - prismatic - cosmic - eclipse - supernova - darkvoid),
        "legacy": board_int(row.get("legacy")),
        "shiny": shiny,
        "prismatic": prismatic,
        "cosmic": cosmic,
        "eclipse": eclipse,
        "supernova": supernova,
        "darkvoid": darkvoid,
    }


def build_club_boards(rows: list[dict], fragment_rows=(), scout_rows=(), quickmatch_rows=(), auction_rows=(), redcard_rows=(), found_rows=()) -> dict[str, list[tuple[int, int]]]:
    """{page key: [(discord id, number), ...] best first}. Players with 0 are left out. Ties: more different clubs, then who joined first.

    `fragment_rows` holds (discord id, fragments owned, player id) for the League fragments page (ties: who joined first).
    """
    boards: dict[str, list] = {key: [] for key, *_rest in CLUB_BOARD_PAGES}
    for row in rows:
        values = club_board_values(row)
        for key in boards:
            if key not in ("fragments", "scouting", "quickmatch", "auctions", "redcard", "found") and values[key] > 0:
                boards[key].append((row["player__discord_id"], values[key], values["kinds"], row["player_id"]))
    for discord_id, amount, player_id in fragment_rows:
        if amount > 0:
            boards["fragments"].append((discord_id, amount, 0, player_id))
    for row in scout_rows:  # (discord id, missions finished, player id, successful missions)
        discord_id, amount, player_id = row[0], row[1], row[2]
        wins = row[3] if len(row) > 3 else None
        if amount > 0:
            note = f"{round(min(wins, amount) / amount * 100)}% success" if wins is not None else ""
            boards["scouting"].append((discord_id, amount, 0, player_id, note))
    for discord_id, amount, player_id in quickmatch_rows:  # (discord id, quick matches won, player id)
        if amount > 0:
            boards["quickmatch"].append((discord_id, amount, 0, player_id))
    for discord_id, amount, player_id in auction_rows:  # (discord id, auctions won, player id)
        if amount > 0:
            boards["auctions"].append((discord_id, amount, 0, player_id))
    for discord_id, amount, player_id in redcard_rows:  # (discord id, Red Card Runs cashed out, player id)
        if amount > 0:
            boards["redcard"].append((discord_id, amount, 0, player_id))
    for discord_id, amount, player_id in found_rows:  # (discord id, clubs found, player id)
        if amount > 0:
            boards["found"].append((discord_id, amount, 0, player_id))
    result = {}
    for key, entries in boards.items():
        entries.sort(key=lambda e: (-e[1], -e[2], e[3]))
        result[key] = [(e[0], e[1], e[4]) if len(e) > 4 and e[4] else (e[0], e[1]) for e in entries]
    return result


async def load_fragment_rows() -> list[tuple[int, int, int]]:
    """(discord id, league logo fragments owned, player id) for every player who has any."""
    rows: list[tuple[int, int, int]] = []
    try:
        valid = {logo.id for logo in await load_logos()}
        async for player in Player.objects.filter(extra_data__has_key=FRAGMENT_KEY).values("id", "discord_id", "extra_data"):
            have = get_fragments(player["extra_data"])
            total = sum(len(numbers) for logo_id, numbers in have.items() if logo_id in valid)
            if total:
                rows.append((player["discord_id"], total, player["id"]))
    except Exception:
        log.exception("Could not load the fragment leaderboard")
    return rows


async def load_quickmatch_rows() -> list[tuple[int, int, int]]:
    """(discord id, quick matches won, player id) for every player who has won one."""
    rows: list[tuple[int, int, int]] = []
    try:
        async for player in Player.objects.filter(extra_data__has_key=QM_KEY).values("id", "discord_id", "extra_data"):
            raw = (player["extra_data"] or {}).get(QSTATS_KEY)
            wins = int(raw.get("qm_wins", 0) or 0) if isinstance(raw, dict) else 0
            if wins > 0:
                rows.append((player["discord_id"], wins, player["id"]))
    except Exception:
        log.exception("Could not load the quick match leaderboard")
    return rows


async def load_found_rows() -> list[tuple[int, int, int]]:
    """(discord id, clubs found with /find club, player id) for every player who has found one."""
    rows: list[tuple[int, int, int]] = []
    try:
        async for player in Player.objects.filter(extra_data__has_key=QSTATS_KEY).values("id", "discord_id", "extra_data"):
            raw = (player["extra_data"] or {}).get(QSTATS_KEY)
            found = int(raw.get("finds_clubs", 0) or 0) if isinstance(raw, dict) else 0
            if found > 0:
                rows.append((player["discord_id"], found, player["id"]))
    except Exception:
        log.exception("Could not load the Find leaderboard")
    return rows


async def load_redcard_rows() -> list[tuple[int, int, int]]:
    """(discord id, Red Card Runs cashed out, player id) for every player who has cashed one out."""
    rows: list[tuple[int, int, int]] = []
    try:
        async for player in Player.objects.filter(extra_data__has_key=RC_KEY).values("id", "discord_id", "extra_data"):
            raw = (player["extra_data"] or {}).get(QSTATS_KEY)
            done = int(raw.get("rc_cashouts", 0) or 0) if isinstance(raw, dict) else 0
            if done > 0:
                rows.append((player["discord_id"], done, player["id"]))
    except Exception:
        log.exception("Could not load the Red Card Run leaderboard")
    return rows


async def load_auction_rows() -> list[tuple[int, int, int]]:
    """(discord id, auctions won, player id) for every player who has won an auction."""
    rows: list[tuple[int, int, int]] = []
    try:
        query = (
            Auction.objects.filter(status=Auction.SOLD, bidder__isnull=False)
            .values("bidder_id", "bidder__discord_id")
            .annotate(won=Count("id"))
        )
        async for row in query:
            rows.append((row["bidder__discord_id"], row["won"], row["bidder_id"]))
    except Exception:
        log.exception("Could not load the auction leaderboard")
    return rows


async def load_club_boards() -> dict[str, list[tuple[int, int]]]:
    """Every leaderboard page (kept for a minute, so many people opening it doesn't hit the database every time)."""
    now = time.monotonic()
    if _club_board_cache["boards"] is not None and now - _club_board_cache["at"] < CLUB_BOARD_CACHE_SECONDS:
        return _club_board_cache["boards"]
    query = (
        ClubOwnership.objects.filter(club__enabled=True)
        .values("player_id", "player__discord_id")
        .annotate(
            total=Sum("count"),
            kinds=Count("id"),
            shiny=Sum("shiny_count"),
            prismatic=Sum("prismatic_count"),
            cosmic=Sum("cosmic_count"),
            eclipse=Sum("eclipse_count"),
            supernova=Sum("supernova_count"),
            darkvoid=Sum("darkvoid_count"),
            legacy=Sum("count", filter=Q(club__is_legacy=True)),
        )
    )
    rows = [row async for row in query]
    boards = build_club_boards(rows, await load_fragment_rows(), await load_scout_rows(), await load_quickmatch_rows(), await load_auction_rows(), await load_redcard_rows(), await load_found_rows())
    _club_board_cache["boards"] = boards
    _club_board_cache["at"] = now
    return boards


BOARD_CAPITAL_WORDS = ("Shiny", "Legacy", "Prismatic", "Cosmic", "Dark", "Eclipse", "Supernova")  # tier names keep their capital in "Most ... clubs"


def board_title_text(title: str) -> str:
    """A page title in the middle of a sentence: lower case, except the club tiers (Shiny, Dark Void, Supernova...)."""
    first = title.split(" ", 1)[0]
    return title if first in BOARD_CAPITAL_WORDS else title.lower()


def club_board_embed(boards: dict, page: int, user_id: int, pages: int | None = None) -> discord.Embed:
    key, title, emoji, blurb = CLUB_BOARD_PAGES[page]
    entries = boards.get(key, [])
    lines = []
    for index, entry in enumerate(entries[:10]):
        discord_id, value = entry[0], entry[1]
        note = f" ({entry[2]})" if len(entry) > 2 and entry[2] else ""  # for example the success rate on the scouting page
        marker = BOARD_MEDALS[index] if index < 3 else f"**{index + 1}.**"
        you = " ◀ you" if discord_id == user_id else ""
        lines.append(f"{marker} <@{discord_id}> - **{value}**{note}{you}")
    text = "\n".join(lines) if lines else f"Nobody has any {board_title_text(title)} yet."
    rank = next((index + 1 for index, entry in enumerate(entries) if entry[0] == user_id), None)
    if rank is None:
        text += "\n\n**Your count: 0**"
    elif rank > 10:
        own = entries[rank - 1]
        own_note = f" ({own[2]})" if len(own) > 2 and own[2] else ""
        text += f"\n\n**Your count: {own[1]}**{own_note} (rank #{rank})"
    embed = discord.Embed(title=f"{emoji} Most {board_title_text(title)}", description=text, color=GOLD)
    embed.set_footer(text=f"{blurb} • Page {page + 1}/{pages or len(CLUB_BOARD_PAGES)}")
    return embed


class ClubBoardView(PagedView):
    """/club leaderboards: the whole server's top 10 for every kind of club, one page each."""

    def __init__(self, user_id: int, boards: dict):
        super().__init__(user_id, len(CLUB_BOARD_PAGES), {})
        self.boards = boards

    def make_embed(self) -> discord.Embed:
        return club_board_embed(self.boards, self.page, self.user_id, self.pages)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your leaderboard. Run /club leaderboards yourself!", ephemeral=True)
            return False
        return True

    async def show(self, interaction: discord.Interaction):
        self.update_buttons()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)


def already_unlocked(extra_data, key: str) -> bool:
    """The extra charm slot lives in the Derby Clash data: once it is unlocked, another one can't be given."""
    item = SHOP_ITEMS.get(key) or {}
    if not item.get("derby_once"):
        return False
    try:
        return load_sibling("derby").get_derby(extra_data)["charm_slots"] >= 2
    except Exception:
        return False


async def give_item(user_id: int, key: str, amount: int) -> tuple[int, int]:
    """Add stored items to a player. Returns (how many were really added, how many they hold now).

    Things you can only have one of (the Penalty Pass, a Streak Revive Token) are never given twice.
    """
    item = SHOP_ITEMS[key]
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        data = dict(player.extra_data or {})
        inventory = get_inventory(data)
        have = inventory.get(key, 0)
        cap = 1 if item.get("once") else int(item.get("hold_max") or 0)
        added = amount if not cap else max(0, min(amount, cap - have))
        if added:
            inventory[key] = have + added
            data[INVENTORY_KEY] = inventory
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])
        return added, have + added


# ---------------------------------------------------------------------------
# Scouting missions: /club scout (pick Normal, Gold or Interstellar inside the command)
# ---------------------------------------------------------------------------

SCOUT_KEY = "catchcoins_scout"  # per player: {"normal": mission, "gold": mission, "interstellar": mission, "last_normal": ISO time, "gold_day": UK date}
SCOUT_MODES = ("normal", "gold", "interstellar")  # each mode has its own mission slot, so up to 3 missions can be out at once
SCOUT_MODE_NAMES = {"normal": "Normal", "gold": "Gold", "interstellar": "Interstellar"}
SCOUT_MODE_EMOJI = {"normal": "🔭", "gold": "🥇", "interstellar": "🌌"}
SCOUT_OTHER_ID = 0  # the "Other clubs" choice: clubs without a league
SCOUT_ACTIVE_KEY = "catchcoins_scout_active"  # only there while a mission is out or its report hasn't been shown (keeps the check cheap)
SCOUT_TRIP = timedelta(hours=4)  # how long the free scouts are away
SCOUT_FAIL_CLUBS = 1  # a failed normal mission still brings one club from the league (no coins)
SCOUT_FAMILY_CLUBS = 3  # clubs from the league you chose when it works (every scouted club comes from that league)
GOLD_SCOUT_TRIP = timedelta(hours=12)
GOLD_SCOUT_PRICE = 500
GOLD_SCOUT_FAMILY_CLUBS = 5  # one of them is at least shiny
GOLD_SCOUT_FAIL_CLUBS = 1  # a failed gold mission still brings one club from the league (and no coins)
INTERSTELLAR_TRIP = timedelta(hours=24)
INTERSTELLAR_PRICE = 5000
INTERSTELLAR_REFUND = INTERSTELLAR_PRICE // 2  # a failed interstellar mission gives half the price back (no clubs)
INTERSTELLAR_SUCCESS_CHANCE = 0.7
INTERSTELLAR_ECLIPSE_SHARE = 0.25  # a successful mission brings a cosmic club, or an eclipse club this often
INTERSTELLAR_SUPERNOVA_SHARE = 0.10  # ...or, rarely, a supernova club (the rest is cosmic)
SCOUT_SUCCESS_CHANCE = 0.7  # for normal, gold and interstellar missions (they all use the same chance)
SCOUT_CHECK_SECONDS = 60  # how often the bot looks for scouts that have come back
SCOUT_ANNOUNCE_TRIES = 3  # how often it tries to post a report before leaving it for /club scout


def scout_time(text) -> datetime | None:
    try:
        moment = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=dt_timezone.utc)


def get_scout(extra_data) -> dict:
    """The player's scouting state, cleaned up: {"normal": mission or None, "gold": ..., "interstellar": ..., "last_normal", "gold_day"}."""
    raw = (extra_data or {}).get(SCOUT_KEY)
    raw = raw if isinstance(raw, dict) else {}
    state = {"normal": None, "gold": None, "interstellar": None, "last_normal": None, "gold_day": None}
    for kind in SCOUT_MODES:
        mission = raw.get(kind)
        if isinstance(mission, dict) and scout_time(mission.get("ends")) is not None and isinstance(mission.get("family"), int):
            state[kind] = dict(mission)
    if scout_time(raw.get("last_normal")) is not None:
        state["last_normal"] = raw["last_normal"]
    if isinstance(raw.get("gold_day"), str):
        state["gold_day"] = raw["gold_day"]
    return state


def scout_pending(mission) -> bool:
    """Is this mission still out, or is its report still waiting to be posted?"""
    if not mission:
        return False
    if mission.get("result") is None:
        return True
    return not mission.get("announced") and int(mission.get("tries", 0) or 0) < SCOUT_ANNOUNCE_TRIES


def store_scout(player: Player, state: dict):
    """Put the scouting state on the player (the caller saves extra_data)."""
    data = dict(player.extra_data or {})
    data[SCOUT_KEY] = state
    if any(scout_pending(state[kind]) for kind in SCOUT_MODES):
        data[SCOUT_ACTIVE_KEY] = True
    else:
        data.pop(SCOUT_ACTIVE_KEY, None)
    player.extra_data = data


def scout_mode(mode) -> str:
    """The mode as text. Older callers pass True for gold and False for normal."""
    if mode is True:
        return "gold"
    if mode in SCOUT_MODES:
        return mode
    return "normal"


def scout_price(mode) -> int:
    return {"gold": GOLD_SCOUT_PRICE, "interstellar": INTERSTELLAR_PRICE}.get(scout_mode(mode), 0)


def scout_trip(mode) -> timedelta:
    return {"gold": GOLD_SCOUT_TRIP, "interstellar": INTERSTELLAR_TRIP}.get(scout_mode(mode), SCOUT_TRIP)


def scout_block_reason(state: dict, mode, now: datetime) -> str | None:
    """Why this player can't send scouts out right now (None if they can)."""
    mission = state[scout_mode(mode)]
    if mission and mission.get("result") is None:
        ends = int(scout_time(mission["ends"]).timestamp())
        return f"Your scouts are still away in **{mission['name']}**. They're back <t:{ends}:R>."
    return None  # the scouts can go out again as soon as they're back (no rest, no daily limit)


async def scout_leagues(player: Player) -> list[dict]:
    """The leagues (families) that can be scouted, with how many of their clubs the player owns. Sorted by name."""
    rows = [row async for row in Club.objects.filter(enabled=True, is_secret=False).values_list("id", "family_id", "family__name")]
    owned = {
        club_id async for club_id in ClubOwnership.objects.filter(player=player, club__enabled=True).values_list("club_id", flat=True)
    }
    leagues: dict[int, dict] = {}
    for club_id, family_id, name in rows:
        name = (name or "").strip()
        if family_id is None or is_other_name(name):  # clubs without a league (or in an "Other" one) are one choice
            family_id, name = SCOUT_OTHER_ID, NO_FAMILY_TITLE
        elif not name:
            continue
        entry = leagues.setdefault(family_id, {"id": family_id, "name": name, "total": 0, "owned": 0})
        entry["total"] += 1
        entry["owned"] += club_id in owned
    return sorted(leagues.values(), key=lambda entry: (entry["id"] == SCOUT_OTHER_ID, entry["name"].lower()))  # "Other clubs" last


def scout_mission_info(mode) -> str:
    """What a mission pays, for the picker."""
    mode = scout_mode(mode)
    gold = mode == "gold"
    if mode == "interstellar":
        chance = int(round(INTERSTELLAR_SUCCESS_CHANCE * 100))
        eclipse = int(round(INTERSTELLAR_ECLIPSE_SHARE * 100))
        supernova = int(round(INTERSTELLAR_SUPERNOVA_SHARE * 100))
        cosmic = 100 - eclipse - supernova
        fail = f"❌ **{100 - chance}%**: **{coins_text(INTERSTELLAR_REFUND)}** back (half the price)" if settings.currency_name else f"❌ **{100 - chance}%**: nothing"
        return (
            f"Pick a league and send your scouts to the stars. They're away for **24 hours**, then I'll post the report here and ping you.\n\n"
            f"✅ **{chance}%**: **1 club** from the league you pick, **{cosmic}%** 🌌 cosmic, **{eclipse}%** 🌑 eclipse or **{supernova}%** 🔮 supernova, and nothing else\n"
            f"{fail}\n\n"
            f"💸 Cost: **{INTERSTELLAR_PRICE} {settings.currency_name}**".strip() + " • Send again as soon as they're back"
        )
    trip = "12 hours" if gold else "4 hours"
    chance = int(round(SCOUT_SUCCESS_CHANCE * 100))
    if gold:
        win = (
            f"✅ **{chance}%**: **{GOLD_SCOUT_FAMILY_CLUBS} clubs** "
            f"from the league you pick, one of them at least shiny"
        )
        fail = f"❌ **{100 - chance}%**: **{GOLD_SCOUT_FAIL_CLUBS} club** from the league"
        cost = f"{GOLD_SCOUT_PRICE} {settings.currency_name}".strip()
        limit = "Send again as soon as they're back"
    else:
        win = f"✅ **{chance}%**: **{SCOUT_FAMILY_CLUBS} clubs** from the league you pick"
        fail = f"❌ **{100 - chance}%**: **{SCOUT_FAIL_CLUBS} club** from the league"
        cost = "Free"
        limit = "Send again as soon as they're back"
    return (
        f"Pick a league and send your scouts. They're away for **{trip}**, then I'll post the report here and ping you.\n\n"
        f"{win}\n{fail}\n\n💸 Cost: **{cost}** • {limit}"
    )


def scout_tier() -> str:
    """The tier of a scouted club in a normal or gold mission: the usual odds, but never eclipse or supernova (only interstellar missions can find them)."""
    while True:
        tier = roll_tier()
        if tier not in ("eclipse", "supernova"):
            return tier


async def scout_rows(family_id: int | None) -> list[tuple[int, bool, float]]:
    """(club id, is legacy, weight) for every enabled club, or only those of one league."""
    query = Club.objects.filter(enabled=True, is_secret=False)
    if family_id == SCOUT_OTHER_ID:
        query = query.filter(Q(family__isnull=True) | Q(family__name__iexact="other clubs") | Q(family__name__iexact="other"))
    elif family_id is not None:
        query = query.filter(family_id=family_id)
    moon = await moon_ids()
    return [(row[0], bool(row[1]), (FEATURED_WEIGHT if row[2] else 1.0) * (BLOOD_MOON_WEIGHT if row[0] in moon else 1)) async for row in query.values_list("id", "is_legacy", "featured")]


def scout_choose(rows: list[tuple[int, bool, float]], count: int) -> list[int]:
    """Pick clubs like a spawn does (1 in 15 legacy, featured clubs 3x). The same club can come up more than once."""
    if not rows or count <= 0:
        return []
    return legacy_sample(rows, count, LEGACY_SPAWN_CHANCE, repeat=True)


async def roll_scout(player: Player, mission: dict, mode) -> dict:
    """Decide how the mission went and give the player the clubs (or the refund of a failed interstellar mission). Returns the result to keep and show."""
    mode = scout_mode(mode)
    gold = mode == "gold"
    success = random.random() < (INTERSTELLAR_SUCCESS_CHANCE if mode == "interstellar" else SCOUT_SUCCESS_CHANCE)
    league_rows = await scout_rows(mission["family"])
    any_rows = await scout_rows(None)
    picks: list[tuple[int, str, str]] = []  # (club id, tier, where it came from)
    coins = 0
    if mode == "interstellar":
        if success:
            roll = random.random()
            tier = "supernova" if roll < INTERSTELLAR_SUPERNOVA_SHARE else "eclipse" if roll < INTERSTELLAR_SUPERNOVA_SHARE + INTERSTELLAR_ECLIPSE_SHARE else "cosmic"
            picks += [(club_id, tier, "league") for club_id in scout_choose(league_rows or any_rows, 1)]
        else:  # no club: half the price comes back
            coins = INTERSTELLAR_REFUND
    elif gold:
        if success:
            ids = scout_choose(league_rows or any_rows, GOLD_SCOUT_FAMILY_CLUBS)
            tiers = [scout_tier() for _ in ids]
            if ids:
                lucky = random.randrange(len(ids))
                if tiers[lucky] == "normal":
                    tiers[lucky] = "shiny"
            picks += [(club_id, tier, "league") for club_id, tier in zip(ids, tiers)]
        else:
            picks += [(club_id, scout_tier(), "league") for club_id in scout_choose(league_rows or any_rows, GOLD_SCOUT_FAIL_CLUBS)]
    elif success:
        picks += [(club_id, scout_tier(), "league") for club_id in scout_choose(league_rows or any_rows, SCOUT_FAMILY_CLUBS)]
    else:
        picks += [(club_id, scout_tier(), "league") for club_id in scout_choose(league_rows or any_rows, SCOUT_FAIL_CLUBS)]
    if not settings.currency_name:
        coins = 0
    found = {club.id: club async for club in Club.objects.filter(id__in={pick[0] for pick in picks})}
    clubs = []
    xp = 0
    for club_id, tier, source in picks:
        club = found.get(club_id)
        if club is None:
            continue
        is_new = await record_find(player, club, tier, source="scouting")
        xp += club_xp(bool(club.is_legacy), tier)
        clubs.append(
            {"id": club.id, "name": club.name, "tier": tier, "new": bool(is_new), "legacy": bool(club.is_legacy), "source": source}
        )
    if coins:
        await player.add_money(coins)
    return {"success": success, "coins": coins, "clubs": clubs, "xp": xp}


async def start_scout(user_id: int, league_id: int, mode, channel_id: int | None, guild_id: int | None):
    """Send the scouts out. `mode` is "normal", "gold" or "interstellar" (True and False still mean gold and normal). Returns (error text or None, the mission or None)."""
    mode = scout_mode(mode)
    gold = mode == "gold"
    price = scout_price(mode)
    now = timezone.now()
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        state = get_scout(player.extra_data)
        reason = scout_block_reason(state, mode, now)
        if reason:
            return reason, None
        league = next((entry for entry in await scout_leagues(player) if entry["id"] == league_id), None)
        if league is None:
            return "That league has no clubs to scout any more. Pick another one.", None
        if price:
            if not settings.currency_name:
                return f"{SCOUT_MODE_NAMES[mode]} scouting isn't available because this bot has no coins.", None
            try:
                await player.remove_money(price)
            except ValueError:
                return f"A {mode} scouting mission costs **{price} {settings.currency_name}** and you have **{player.money}**.", None
        kind = mode
        mission = {
            "gold": gold,
            "mode": mode,
            "family": league_id,
            "name": league["name"],
            "start": now.isoformat(),
            "ends": (now + scout_trip(mode)).isoformat(),
            "channel": channel_id,
            "guild": guild_id,
            "result": None,
            "announced": False,
            "tries": 0,
        }
        state[kind] = mission
        try:
            store_scout(player, state)
            await player.asave(update_fields=["extra_data"])
        except Exception:
            log.exception("Could not send the scouts out")
            if price:
                await player.add_money(price)
            return "Something went wrong, so nothing was charged. Try again.", None
    return None, mission


async def complete_scout(user_id: int, kind: str) -> dict | None:
    """Pay out a mission whose trip is over (clubs and coins). Returns the mission with its result, or None if there was nothing to do."""
    async with user_lock(user_id):
        player = await Player.objects.filter(discord_id=user_id).afirst()
        if player is None:
            return None
        state = get_scout(player.extra_data)
        mission = state[kind]
        ends = scout_time(mission["ends"]) if mission else None
        if mission is None or mission.get("result") is not None or ends is None or ends > timezone.now():
            return None
        mission["result"] = await roll_scout(player, mission, kind)
        mission["gold"] = kind == "gold"
        mission["mode"] = kind
        state[kind] = mission
        store_scout(player, state)
        await player.asave(update_fields=["extra_data"])
        return dict(mission)


async def mark_scout_reported(user_id: int, kind: str, posted: bool):
    """Remember that a report was posted (or that posting it failed once more)."""
    async with user_lock(user_id):
        player = await Player.objects.filter(discord_id=user_id).afirst()
        if player is None:
            return
        state = get_scout(player.extra_data)
        mission = state[kind]
        if mission is None or mission.get("result") is None:
            return
        mission["tries"] = int(mission.get("tries", 0) or 0) + 1
        if posted:
            mission["announced"] = True
        state[kind] = mission
        store_scout(player, state)
        await player.asave(update_fields=["extra_data"])


def build_scout_report(items, title: str, subtitle: str) -> bytes:
    """The picture in a scouting report: every club that was found, on its own tier card."""
    tile, gap, pad, head = 220, 18, 26, 92
    total = len(items) * tile + (len(items) - 1) * gap
    width = max(total + 2 * pad, 560)
    height = head + tile + 48 + pad
    canvas = Image.new("RGB", (width, height), (19, 21, 30))
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.text((pad, 18), title, font=get_font(34), fill=(255, 255, 255, 255))
    draw.text((pad, 60), subtitle, font=get_font(22), fill=(176, 184, 204, 255))
    x = (width - total) // 2
    name_font = get_font(22)
    for data, kind, tier, name, source in items:
        card = make_tile(data, (tile, tile), kind, tier, radius=22)
        canvas.paste(card, (x, head), card)
        if tier in TIER_EMOJI:
            icon = tier_icon(tier, 26)
            canvas.paste(icon, (x + tile - 34, head + 8), icon)
        label = fit_text(draw, name, name_font, tile)
        draw.text((x + (tile - draw.textlength(label, font=name_font)) / 2, head + tile + 10), label, font=name_font, fill=(255, 255, 255, 255))
        x += tile + gap
    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


async def scout_report(user_id: int, mission: dict, public: bool):
    """The report for a finished mission: (embed, file or None). `public` says it's posted for everyone to see."""
    result = mission["result"]
    mode = scout_mode(mission.get("mode") or ("gold" if mission.get("gold") else "normal"))
    gold = mode == "gold"
    stars = mode == "interstellar"
    league = mission["name"]
    success = bool(result["success"])
    lines = []
    if public:
        lines.append(f"<@{user_id}>'s scouts are back from **{league}**!")
    else:
        lines.append(f"Your scouts are back from **{league}**!")
    if not success:
        lines.append(
            "They got lost in space, but half of the price was sent back."
            if stars
            else "They struggled to find anyone worth signing, but brought one club back."
        )
    lines.append("")
    if result["coins"]:
        lines.append(f"💰 **+{coins_text(result['coins'])}** back")
    for club in result["clubs"]:
        mark = TIER_EMOJI.get(club["tier"], "")
        star = f"{LEGACY_MARK} " if club["legacy"] else ""
        lines.append(f"{(mark + ' ') if mark else ''}{star}**{club['name']}** ({'New' if club['new'] else 'Duplicate'})")
    if not result["clubs"] and not result["coins"]:
        lines.append("Nothing came back this time.")
    if stars:
        title = "🌌 Interstellar scouting mission complete!" if success else "🌌 The interstellar scouts got lost"
    else:
        title = ("🥇 Gold scouting mission complete!" if gold else "🔭 Scouting mission complete!") if success else (
            "🥇 The gold scouts struggled" if gold else "🔭 The scouts struggled"
        )
    embed = discord.Embed(title=title, description="\n".join(lines), color=GREEN if success else ORANGE)
    embed.set_footer(text=f"Next mission: /{CLUB_GROUP} scout")
    file = None
    if result["clubs"]:
        try:
            found = {club.id: club async for club in Club.objects.filter(id__in=[c["id"] for c in result["clubs"]])}
            items = []
            for entry in result["clubs"]:
                club = found.get(entry["id"])
                if club is None:
                    continue
                data = await asyncio.to_thread(read_image, club)
                items.append((data, moon_kind(club, entry["tier"]), entry["tier"], entry["name"], entry["source"]))
            if items:
                image = await asyncio.to_thread(
                    build_scout_report, items, "INTERSTELLAR SCOUT REPORT" if stars else "GOLD SCOUT REPORT" if gold else "SCOUT REPORT", f"{league}  -  {len(items)} club{'s' if len(items) != 1 else ''} found"
                )
                embed.set_image(url="attachment://scout.png")
                file = discord.File(io.BytesIO(image), filename="scout.png")
        except Exception:
            log.exception("Could not draw the scouting report")
    return embed, file


async def post_scout_report(bot, user_id: int, mission: dict):
    """Post a finished mission's report where the scouts were sent from (and ping the player), or in their DMs. Returns (posted, channel)."""

    async def kwargs():
        embed, file = await scout_report(user_id, mission, True)
        out = {
            "content": f"<@{user_id}>",
            "embed": embed,
            "allowed_mentions": discord.AllowedMentions(users=[discord.Object(id=user_id)]),
        }
        if file is not None:
            out["file"] = file
        return out

    channel = None
    channel_id = mission.get("channel")
    if channel_id:
        try:
            channel = bot.get_channel(int(channel_id)) or await bot.fetch_channel(int(channel_id))
            await channel.send(**await kwargs())
            return True, channel
        except Exception:
            log.warning("Could not post a scouting report in channel %s", channel_id, exc_info=True)
            channel = None
    try:
        user = bot.get_user(user_id) or await bot.fetch_user(user_id)
        await user.send(**await kwargs())
        return True, None
    except Exception:
        log.warning("Could not DM a scouting report to %s", user_id, exc_info=True)
    return False, None


async def finish_due_scouts(bot):
    """Pay out every mission whose trip is over and post its report. Runs every minute."""
    now = timezone.now()
    rows = [row async for row in Player.objects.filter(extra_data__has_key=SCOUT_ACTIVE_KEY).values("discord_id", "extra_data")]
    for row in rows:
        user_id = row["discord_id"]
        state = get_scout(row["extra_data"])
        for kind in SCOUT_MODES:
            mission = state[kind]
            if not mission:
                continue
            try:
                fresh = False
                if mission.get("result") is None:
                    ends = scout_time(mission["ends"])
                    if ends is None or ends > now:
                        continue
                    mission = await complete_scout(user_id, kind)
                    if mission is None:
                        continue
                    fresh = True
                elif mission.get("announced") or int(mission.get("tries", 0) or 0) >= SCOUT_ANNOUNCE_TRIES:
                    continue
                posted, channel = await post_scout_report(bot, user_id, mission)
                await mark_scout_reported(user_id, kind, posted)
                if fresh:
                    result = mission["result"]
                    await fire_quest(
                        user_id,
                        {"kind": "scout", "gold": kind == "gold", "success": bool(result["success"]), "xp": result["xp"]},
                        None,
                        channel,
                    )
            except Exception:
                log.exception("Could not finish a scouting mission")


class ScoutTrips(commands.Cog):
    """Looks for scouts that have come back, every minute."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.check_trips.start()

    async def cog_unload(self):
        self.check_trips.cancel()

    @tasks.loop(seconds=SCOUT_CHECK_SECONDS)
    async def check_trips(self):
        try:
            await load_shop_rows()  # keeps the admin panel's shop settings fresh for quests and the shop
        except Exception:
            log.exception("The shop settings check failed")
        try:
            await finish_due_scouts(self.bot)
        except Exception:
            log.exception("The scouting check failed")

    @check_trips.before_loop
    async def before_check(self):
        await self.bot.wait_until_ready()


class ScoutView(discord.ui.View):
    """The /club scout picker: choose Normal, Gold or Interstellar, then a league (25 at a time), then send the scouts."""

    PER_PAGE = 25

    def __init__(self, user_id: int, mode, leagues: list[dict], money: int, channel_id, guild_id, state: dict | None = None):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.mode = scout_mode(mode)
        self.state = state or {}  # the player's scouting state, to see which modes are away
        self.leagues = leagues
        self.money = money
        self.channel_id = channel_id
        self.guild_id = guild_id
        self.page = 0
        self.picked: int | None = None
        self.message = None
        self.sync()

    @property
    def pages(self) -> int:
        return max(1, -(-len(self.leagues) // self.PER_PAGE))

    @property
    def gold(self) -> bool:
        return self.mode == "gold"

    def away(self, mode: str) -> bool:
        mission = self.state.get(mode)
        return bool(mission) and mission.get("result") is None

    def sync(self):
        self.mode_select.options = [
            discord.SelectOption(
                label=f"{SCOUT_MODE_NAMES[mode]} scouting"[:100],
                value=mode,
                emoji=SCOUT_MODE_EMOJI[mode],
                description=("Scouts are still away" if self.away(mode) else scout_mode_blurb(mode))[:100],
                default=mode == self.mode,
            )
            for mode in SCOUT_MODES
        ]
        start = self.page * self.PER_PAGE
        shown = self.leagues[start : start + self.PER_PAGE]
        self.league_select.options = [
            discord.SelectOption(
                label=entry["name"][:100],
                value=str(entry["id"]),
                description=f"{entry['owned']}/{entry['total']} clubs owned",
                default=entry["id"] == self.picked,
            )
            for entry in shown
        ] or [discord.SelectOption(label="No leagues yet", value="0")]
        self.league_select.placeholder = f"Pick a league (page {self.page + 1}/{self.pages})" if self.pages > 1 else "Pick a league"
        self.league_select.disabled = not shown
        self.prev_button.disabled = self.page <= 0
        self.next_button.disabled = self.page >= self.pages - 1
        self.prev_button.row = self.next_button.row = 2
        self.send_button.disabled = self.picked is None or self.away(self.mode)
        price = scout_price(self.mode)
        self.send_button.label = (f"Send scouts ({price} {settings.currency_name})" if price else "Send scouts")[:80]
        if self.pages <= 1:
            for button in (self.prev_button, self.next_button):
                button.disabled = True

    def make_embed(self) -> discord.Embed:
        title = f"{SCOUT_MODE_EMOJI[self.mode]} {SCOUT_MODE_NAMES[self.mode]} scouting mission"
        text = scout_mission_info(self.mode)
        if scout_price(self.mode):
            text += f" • You have **{self.money} {settings.currency_name}**"
        embed = discord.Embed(title=title, description=text, color=GOLD if self.gold else discord.Color.purple() if self.mode == "interstellar" else GREEN)
        if self.away(self.mode):
            mission = self.state[self.mode]
            ends = int(scout_time(mission["ends"]).timestamp())
            embed.add_field(name="Still away", value=f"Your scouts are in **{mission['name']}**. They're back <t:{ends}:R>.", inline=False)
        if self.picked is not None:
            league = next((entry for entry in self.leagues if entry["id"] == self.picked), None)
            if league is not None:
                embed.add_field(name="Chosen league", value=f"**{league['name']}** ({league['owned']}/{league['total']} clubs owned)", inline=False)
        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(f"This isn't your mission. Run /{CLUB_GROUP} scout yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except Exception:
                pass

    @discord.ui.select(placeholder="Pick a mission", options=[discord.SelectOption(label="-", value="normal")], row=0)
    async def mode_select(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.mode = scout_mode(select.values[0])
        self.sync()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.select(placeholder="Pick a league", options=[discord.SelectOption(label="-", value="0")], row=1)
    async def league_select(self, interaction: discord.Interaction, select: discord.ui.Select):
        try:
            self.picked = int(select.values[0])
        except (ValueError, IndexError):
            self.picked = None
        self.sync()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="Previous", emoji="◀️", style=discord.ButtonStyle.secondary, row=2)
    async def prev_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = max(0, self.page - 1)
        self.sync()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="Next", emoji="▶️", style=discord.ButtonStyle.secondary, row=2)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = min(self.pages - 1, self.page + 1)
        self.sync()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="Send scouts", emoji="🚀", style=discord.ButtonStyle.success, row=3)
    async def send_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.picked is None:
            await interaction.response.send_message("Pick a league first.", ephemeral=True)
            return
        await interaction.response.defer()
        error, mission = await start_scout(self.user_id, self.picked, self.mode, self.channel_id, self.guild_id)
        self.stop()
        if error:
            await interaction.edit_original_response(embed=discord.Embed(title="🔭 Can't send the scouts", description=error, color=RED), view=None)
            return
        ends = int(scout_time(mission["ends"]).timestamp())
        embed = discord.Embed(
            title=f"{SCOUT_MODE_EMOJI[self.mode]} {SCOUT_MODE_NAMES[self.mode]} scouts sent!",
            description=(
                f"<@{self.user_id}>'s scouts are on their way to **{mission['name']}**.\n"
                f"They're back <t:{ends}:R>. I'll post the report in this channel and ping them."
            ),
            color=GOLD if self.gold else discord.Color.purple() if self.mode == "interstellar" else GREEN,
        )
        try:  # the picker is private, so the "sent" message goes out for everyone to see and the picker just closes
            await interaction.followup.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            log.exception("Could not post the scouts-sent message")
            await interaction.edit_original_response(embed=embed, view=None)
            return
        await interaction.edit_original_response(content="Your scouts are away! 🚀", embed=None, view=None)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.danger, row=3)
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="Scouting cancelled.", embed=None, view=None)


def scout_mode_blurb(mode: str) -> str:
    """One line for the mode menu."""
    coin = settings.currency_name or "coins"
    normal, interstellar = int(round(SCOUT_SUCCESS_CHANCE * 100)), int(round(INTERSTELLAR_SUCCESS_CHANCE * 100))
    return {
        "normal": f"Free • back in 4 hours • {normal}% success",
        "gold": f"{GOLD_SCOUT_PRICE} {coin} • back in 12 hours • {normal}% success",
        "interstellar": f"{INTERSTELLAR_PRICE} {coin} • back in 24 hours • {interstellar}% success",
    }[mode]


async def scout_command(interaction: discord.Interaction, mode=None):
    """/club scout: opens the picker. `mode` is the mode that starts selected (the first one that is free to send if left out)."""
    now = timezone.now()
    player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
    state = get_scout(player.extra_data)
    # a finished mission whose report couldn't be posted: show it here
    for kind in SCOUT_MODES:
        mission = state[kind]
        if mission and mission.get("result") is not None and not mission.get("announced"):
            embed, file = await scout_report(interaction.user.id, mission, False)
            kwargs = {"embed": embed, "ephemeral": True}
            if file is not None:
                kwargs["file"] = file
            await interaction.response.send_message(**kwargs)
            async with user_lock(interaction.user.id):
                fresh, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
                fresh_state = get_scout(fresh.extra_data)
                if fresh_state[kind] and fresh_state[kind].get("result") is not None:
                    fresh_state[kind]["announced"] = True
                    store_scout(fresh, fresh_state)
                    await fresh.asave(update_fields=["extra_data"])
            return
    free = [kind for kind in SCOUT_MODES if scout_block_reason(state, kind, now) is None]
    if not free:  # all three are out
        lines = [
            f"{SCOUT_MODE_EMOJI[kind]} **{SCOUT_MODE_NAMES[kind]}**: {state[kind]['name']}, back <t:{int(scout_time(state[kind]['ends']).timestamp())}:R>"
            for kind in SCOUT_MODES
        ]
        await interaction.response.send_message("All your scouts are away right now:\n" + "\n".join(lines), ephemeral=True)
        return
    leagues = await scout_leagues(player)
    if not leagues:
        await interaction.response.send_message("There are no leagues to scout yet.", ephemeral=True)
        return
    start = scout_mode(mode) if mode is not None and scout_mode(mode) in free else free[0]
    view = ScoutView(interaction.user.id, start, leagues, player.money, interaction.channel_id, interaction.guild_id, state)
    await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)
    try:
        view.message = await interaction.original_response()
    except Exception:
        view.message = None


async def load_scout_rows() -> list[tuple[int, int, int, int]]:
    """(discord id, scouting missions finished, player id, successful missions) for every player who has scouted."""
    rows: list[tuple[int, int, int, int]] = []
    try:
        async for player in Player.objects.filter(extra_data__has_key=SCOUT_KEY).values("id", "discord_id", "extra_data"):
            raw = (player["extra_data"] or {}).get(QSTATS_KEY)
            done = int(raw.get("scouts_done", 0) or 0) if isinstance(raw, dict) else 0
            wins = int(raw.get("scout_wins", 0) or 0) if isinstance(raw, dict) else 0
            if done > 0:
                rows.append((player["discord_id"], done, player["id"], wins))
    except Exception:
        log.exception("Could not load the scouting leaderboard")
    return rows


# ---------------------------------------------------------------------------
# /club help: every command of the package, sorted into categories
# ---------------------------------------------------------------------------

HELP_GROUPS = ("earncoins", GUESS_GROUP, CLUB_GROUP, "penalty", "auction", QUESTS_GROUP, "redcard", "derbyclash", "sangue", "season", "bank", "find", "clubtrade", "bingo", "picks", "sacrifice", "events", "transferagent", "champions", "adminclub")  # command groups that belong to the package
HELP_TOP: tuple = ()  # single commands (none left: the guess modes are all in /guess now) that belong to the package
HELP_ADMIN = ("club resetprogress", "adminclub itemgive", "adminclub spawnchannel", "auction channel", "auction pingrole", "sacrifice marketchannel", "sacrifice marketpingrole", "derbyclash grant", "bank channel", "transferagent channel", "transferagent postnow", "transferagent role", "earncoins admin")  # only shown to admins
HELP_CATEGORIES = (
    ("📚", "Your collection", ("club gallery", "club collection", "club info", "club last", "clubtrade", "club showcase", "club favourite", "club theme", "club frame", "club title", "club leaderboards", "club inventory", "club help")),
    ("🪙", "Economy", ("club shop", "bank", "auction")),
    ("🎁", "Rewards", ("earncoins daily", "earncoins weekly", "earncoins club", "earncoins income", "clubpack daily", "clubpack weekly", "picks daily", "picks weekly", "club pass", "quests daily", "quests weekly", "club rankup")),
    ("🔍", "Guessing", tuple(f"{GUESS_GROUP} {mode}" for mode in GUESS_MODES) + ("club puzzle", "club puzzle-hard")),
    ("⚽", "Penalties & Matches", ("penalty", "club quickmatch")),
    ("🎮", "Games", ("redcard", "find", "club lottery", "club scout", "sacrifice altar", "sacrifice market", "sacrifice graveyard", "events list", "club coindrop", "bingo card")),
    ("⚔️", "Derby Clash", ("derbyclash", "sangue")),
    ("🏟️", "Season", ("season setup", "season league", "season start", "season matchday", "season table", "season fixtures", "season brackets", "season cup", "season opponent", "season team", "season prizes", "season history", "season abandon", "champions matchday", "champions groups", "champions bracket", "champions tie", "champions abandon")),
)


def help_pages(command_list, admin: bool) -> list:
    """[(emoji, title, [(command name, description), ...]), ...] built from the commands the bot really has."""
    entries = []
    for cmd in command_list:
        if not isinstance(cmd, app_commands.Command):
            continue
        root = cmd.root_parent
        top = root.name if root is not None else cmd.name
        if top not in HELP_GROUPS and top not in HELP_TOP:
            continue
        name = cmd.qualified_name
        if name in HELP_ADMIN and not admin:
            continue
        entries.append((name, (cmd.description or "").strip() or "-"))

    def matches(name: str, prefix: str) -> bool:
        return name == prefix or name.startswith(prefix + " ")

    pages = []
    used = set()
    for emoji, title, prefixes in HELP_CATEGORIES:
        rows = []
        for index, prefix in enumerate(prefixes):
            for name, desc in entries:
                if name not in used and matches(name, prefix) and name not in HELP_ADMIN:
                    rows.append((index, name, desc))
                    used.add(name)
        rows.sort()
        if rows:
            pages.append((emoji, title, [(n, d) for _, n, d in rows]))
    admin_rows = [(n, d) for n, d in entries if n in HELP_ADMIN]
    if admin_rows:
        pages.append(("🛠️", "Admin only", sorted(admin_rows)))
        used.update(n for n, _ in admin_rows)
    rest = sorted((n, d) for n, d in entries if n not in used)
    if rest:
        pages.append(("📌", "More", rest))
    return pages


class HelpView(discord.ui.View):
    def __init__(self, user_id: int, pages: list):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.pages = pages
        options = [discord.SelectOption(label="Overview", value="-1", emoji="📖", description="All the categories")]
        for index, (emoji, title, rows) in enumerate(pages[:24]):
            options.append(discord.SelectOption(label=title, value=str(index), emoji=emoji, description=f"{len(rows)} commands"))
        self.menu = discord.ui.Select(placeholder="Pick a category...", options=options)
        self.menu.callback = self.picked
        self.add_item(self.menu)

    def overview(self) -> discord.Embed:
        lines = [f"{emoji} **{title}** - {len(rows)} commands" for emoji, title, rows in self.pages]
        embed = discord.Embed(
            title="📖 Clubs Dex help",
            description="Pick a category in the menu below to see its commands.\n\n" + "\n".join(lines),
            color=GOLD,
        )
        return embed

    def page(self, index: int) -> discord.Embed:
        emoji, title, rows = self.pages[index]
        text = "\n".join(f"`/{name}` - {desc}" for name, desc in rows)
        return discord.Embed(title=f"{emoji} {title}", description=text[:4000], color=GOLD)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your help menu. Run /club help yourself!", ephemeral=True)
            return False
        return True

    async def picked(self, interaction: discord.Interaction):
        index = int(self.menu.values[0])
        embed = self.overview() if index < 0 else self.page(index)
        await interaction.response.edit_message(embed=embed, view=self)


# ===================================================================== Bounties (/sacrifice altar, /sacrifice market)
BOUNTY_PLAN = {
    # kind: (bounties running at once, copies that fill one, coins per copy, prismatic packs per copy)
    "normal": (5, 10, 750, 0),
    "shiny": (3, 5, 2000, 0),
    "special": (2, 2, 5000, 1),
    "legacy": (2, 5, 750, 0),  # page 3: two legacy clubs, normal copies
    "legshiny": (1, 2, 2000, 0),  # page 3: one legacy club, shiny copies
}
BOUNTY_PAGES = (("normal",), ("shiny", "special"), ("legacy", "legshiny"))  # page 1: normal, page 2: shiny and prismatic, page 3: legacy
BOUNTY_PAGE_NAMES = ("Page 1 · Normal", "Page 2 · Shiny & Prismatic", "Page 3 · Legacy")
BOUNTY_KIND_TEXT = {"normal": "🟢 Normal copies", "shiny": "💎 Shiny copies", "special": "🌈 Prismatic", "legacy": "⭐ Legacy (normal copies)", "legshiny": "⭐ Legacy (shiny copies)"}
BOUNTY_KIND_TIERS = {"normal": ("normal",), "shiny": ("shiny",), "special": ("prismatic",), "legacy": ("normal",), "legshiny": ("shiny",)}
LEGACY_BOUNTY_KINDS = ("legacy", "legshiny")  # bounties of legacy clubs (they go on sale in the market like the others, but are never part of the Sangue prize)
SANGUE_BOUNTY_KINDS = ("normal", "shiny", "special")  # the 10 clubs of page 1 and page 2
BOUNTY_REFRESH_DAYS = 5  # a bounty nobody has put a copy into for this long is swapped for a new one (its copies go to the market)
BOUNTY_FINISH_BONUS = 500  # extra coins for the player who gives the copy that fills a bounty
MARKET_TIERS = ("normal", "shiny", "prismatic")  # sacrificed copies of these versions go on sale in /sacrifice market (as Dark Void copies)
MARKET_PRICE = 5000  # every Dark Void copy costs this, except legacy clubs
LEGACY_MARKET_PRICE = 7500  # a legacy club in the Dark Void Market costs more
MARKET_STOCK = 3  # copies on sale per club, shared by everyone (a sacrifice tops it up to 3, never above)
BOUNTY_LOCK = asyncio.Lock()  # one bounty change at a time
MARKET_BOT: list = [None]  # the bot, for the Dark Void Market messages (set when the /sacrifice commands load)


def bounty_reward_text(kind: str) -> str:
    _, _, coins, packs = BOUNTY_PLAN[kind]
    text = f"**{coins:,}** {money_name()}"
    if packs:
        text += f" + {packs} 🌈 prismatic pack"
    return text + " per copy"


async def ensure_bounties() -> list:
    """The running bounties (see _ensure_bounties). Any club that has just left the altar with copies waiting is announced in the market channel."""
    out = await _ensure_bounties()
    try:
        load_sibling("market").schedule_announce(MARKET_BOT[0])
    except Exception:
        log.exception("Could not start the market announcements")
    return out


async def _ensure_bounties() -> list:
    """The running bounties, in order (5 normal, then 3 shiny, then 2 prismatic: page 1 and page 2). Finished ones are replaced here, and so are
    bounties that nobody gave a copy to for 5 days."""
    async with BOUNTY_LOCK:
        old = timezone.now() - timedelta(days=BOUNTY_REFRESH_DAYS)
        await Bounty.objects.filter(active=True).filter(Q(last_sacrificed__lt=old) | Q(last_sacrificed__isnull=True, created__lt=old)).aupdate(active=False)
        active = [b async for b in Bounty.objects.select_related("club").filter(active=True, club__enabled=True)]
        clubs = [pk async for pk in Club.objects.filter(enabled=True, is_secret=False, is_legacy=False).values_list("id", flat=True)]  # base clubs only
        legacy_clubs = [pk async for pk in Club.objects.filter(enabled=True, is_secret=False, is_legacy=True).values_list("id", flat=True)]  # page 3
        out = []
        stocked = {cid async for cid in BountyListing.objects.filter(stock__gt=0).values_list("club_id", flat=True)}  # clubs with copies waiting in the market
        for kind, (count, needed, _coins, _packs) in BOUNTY_PLAN.items():
            mine = [b for b in active if b.kind == kind][:count]
            pool = legacy_clubs if kind in LEGACY_BOUNTY_KINDS else clubs
            while len(mine) < count and pool:
                taken = {b.club_id for b in mine} | {b.club_id for b in active}
                choices = [pk for pk in pool if pk not in taken and pk not in stocked] or [pk for pk in pool if pk not in taken] or pool  # a club with copies in the market is picked last, so they can go on sale
                bounty = await Bounty.objects.acreate(club_id=random.choice(choices), kind=kind, needed=needed)
                made = await Bounty.objects.select_related("club").aget(pk=bounty.pk)
                mine.append(made)
                active.append(made)
            out.extend(mine)
        return out


async def stock_listing(club_id: int):
    """A club was sacrificed: its Dark Void listing is created with 3 copies, or topped up to 3 (never above). Copies are shared by everyone."""
    listing = await BountyListing.objects.filter(club_id=club_id).afirst()
    if listing is None:
        await BountyListing.objects.acreate(club_id=club_id, stock=MARKET_STOCK, buyers=[], announced=False)  # announced when the club leaves the altar
    elif listing.stock <= 0:  # it sold out (and was still shown as sold out): a fresh listing, everyone can buy again
        listing.stock = MARKET_STOCK
        listing.buyers = []
        listing.announced = False
        await listing.asave(update_fields=["stock", "buyers", "announced", "updated"])
    else:  # topped up (or already full): the club was on the altar, so it is announced again when it is back on the market
        listing.stock = max(listing.stock, MARKET_STOCK)
        listing.announced = False
        await listing.asave(update_fields=["stock", "announced", "updated"])


def bounty_copies(row, kind: str) -> dict:
    """{tier: copies} of the versions of a club that count for this bounty kind."""
    if row is None:
        return {}
    return {tier: copies_of(row, tier) for tier in BOUNTY_KIND_TIERS[kind] if copies_of(row, tier) > 0}


async def sacrifice_copies(user_id: int, bounty_id: int, tier: str, qty: int):
    """Give copies of a club to a bounty. Returns (error text or None, info dict)."""
    async with BOUNTY_LOCK:
        bounty = await Bounty.objects.select_related("club").filter(pk=bounty_id, active=True).afirst()
        if bounty is None or bounty.filled >= bounty.needed:
            return "That bounty is already finished. A new one took its place.", None
        if tier not in BOUNTY_KIND_TIERS[bounty.kind]:
            return "That version doesn't count for this bounty.", None
        qty = max(1, min(int(qty), bounty.needed - bounty.filled))
        _count, _needed, coins, packs = BOUNTY_PLAN[bounty.kind]
        async with user_lock(user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=user_id)
            row = await ClubOwnership.objects.filter(player=player, club_id=bounty.club_id).afirst()
            in_auctions = (await listed_copies(player, bounty.club_id)).get((bounty.club_id, tier), 0)  # still yours, but up for auction
            have = max(0, (copies_of(row, tier) if row else 0) - in_auctions)
            if have < qty:
                if in_auctions:
                    return f"You only have {have} of those copies free ({in_auctions} more {'is' if in_auctions == 1 else 'are'} in your running auctions).", None
                return f"You only have {have} of those copies.", None
            try:
                derby = load_sibling("derby").get_derby(player.extra_data)
                if bounty.club_id in derby["squad"] and row.count - qty <= 0:
                    return f"That's your last copy of {bounty.club.name} and it's in your Derby Clash squad. Swap it out in /derbyclash setup first.", None
            except Exception:
                log.exception("Could not check the Derby Clash squad")
            if qty >= row.count:
                try:
                    await keep_unlocked_frames(player)  # before the last copy leaves: earned frames stay yours
                except Exception:
                    log.exception("Could not keep the unlocked frames")
            taken = 0
            for _ in range(qty):
                if await take_copy(player, bounty.club_id, tier):
                    taken += 1
                else:
                    break
            if taken < qty:  # should never happen: give back what was taken
                for _ in range(taken):
                    await record_find(player, bounty.club, tier, track=False)
                return "Your copies changed while this was running. Nothing was taken.", None
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        if not await ClubOwnership.objects.filter(player=player, club_id=bounty.club_id).aexists():
            await drop_favourite(user_id, bounty.club_id)
        bounty.filled += taken
        bounty.last_sacrificed = timezone.now()
        finished = bounty.filled >= bounty.needed
        if finished:
            bounty.active = False
        await bounty.asave(update_fields=["filled", "active", "last_sacrificed"])
        if tier in MARKET_TIERS and taken > 0:  # the club goes on sale in /sacrifice market as Dark Void copies (once it is off the bounty list)
            try:
                await stock_listing(bounty.club_id)
            except Exception:
                log.exception("Could not put the sacrificed copies in the Dark Void Market")
    if taken > 0:
        try:
            await bury_copies(user_id, bounty.club_id, tier, taken)
        except Exception:
            log.exception("Could not write the sacrificed copies in the graveyard")
    total = coins * taken
    bonus = BOUNTY_FINISH_BONUS if finished else 0
    total += bonus
    if total:
        await pay_coins(user_id, total)
    if packs:
        await give_item(user_id, "prismatic_pack", packs * taken)
    if finished:
        await ensure_bounties()  # the next one is there at once
    return None, {"club": bounty.club, "tier": tier, "qty": taken, "coins": total, "packs": packs * taken, "finished": finished, "kind": bounty.kind, "bonus": bonus}


def bounty_done_text(info: dict) -> str:
    """What a player is told after a sacrifice (one version or sacrifice all)."""
    done = f"🎯 You gave **{info['qty']}x {info['club'].name}** and got **{info['coins']:,}** {money_name()}"
    if info["packs"]:
        done += f" and **{info['packs']}** 🌈 prismatic pack{'s' if info['packs'] != 1 else ''} (open them in /{CLUB_GROUP} inventory)"
    done += "."
    if info["finished"]:
        done += f"\n✅ You filled the bounty! That includes a **+{info.get('bonus', BOUNTY_FINISH_BONUS):,}** {money_name()} bonus for the last copy. A new one took its place."
    return done


async def sacrifice_plan(user_id: int, bounty):
    """([(version, copies)], ownership row): every free copy that counts for this bounty, up to what it still needs.
    The least valuable version is used first. Copies in running auctions are left alone."""
    player, _ = await Player.objects.aget_or_create(discord_id=user_id)
    row = await ClubOwnership.objects.filter(player=player, club_id=bounty.club_id).afirst()
    listed = await listed_copies(player, bounty.club_id)
    room = bounty.needed - bounty.filled
    plan = []
    for tier in BOUNTY_KIND_TIERS[bounty.kind]:
        free = max(0, (copies_of(row, tier) if row else 0) - listed.get((bounty.club_id, tier), 0))
        take = min(free, room)
        if take > 0:
            plan.append((tier, take))
            room -= take
        if room <= 0:
            break
    return plan, row


async def sacrifice_everything(user_id: int, bounty_id: int, plan: list):
    """Sacrifice all the (version, copies) of a plan. Returns (error text or None, summed info or None). A problem part-way stops it
    and says what was already given."""
    total = {"qty": 0, "coins": 0, "packs": 0, "finished": False, "bonus": 0, "club": None, "kind": None}
    problem = None
    for tier, qty in plan:
        error, info = await sacrifice_copies(user_id, bounty_id, tier, qty)
        if error:
            problem = error
            break
        total["club"], total["kind"] = info["club"], info["kind"]
        for key in ("qty", "coins", "packs", "bonus"):
            total[key] += info[key]
        total["finished"] = total["finished"] or info["finished"]
    if total["club"] is None:
        return problem, None
    return problem, total


async def sacrifice_plan_all(user_id: int, bounties: list) -> list:
    """What "Sacrifice all" would do across every running bounty (both pages): one entry per bounty that gets copies, with the versions
    and copies, the coins and packs, and whether it fills the bounty. The least valuable version goes first and copies in running
    auctions are left alone."""
    player, _ = await Player.objects.aget_or_create(discord_id=user_id)
    listed = await listed_copies(player)
    rows = {row.club_id: row async for row in ClubOwnership.objects.filter(player=player, club_id__in=[b.club_id for b in bounties])}
    used: dict = {}
    taken_from_club: dict = {}
    entries = []
    for number, bounty in enumerate(bounties, start=1):
        row = rows.get(bounty.club_id)
        room = bounty.needed - bounty.filled
        plan = []
        for tier in BOUNTY_KIND_TIERS[bounty.kind]:
            key = (bounty.club_id, tier)
            free = max(0, (copies_of(row, tier) if row else 0) - listed.get(key, 0) - used.get(key, 0))
            take = min(free, room)
            if take > 0:
                plan.append((tier, take))
                used[key] = used.get(key, 0) + take
                room -= take
            if room <= 0:
                break
        if not plan:
            continue
        qty = sum(n for _, n in plan)
        taken_from_club[bounty.club_id] = taken_from_club.get(bounty.club_id, 0) + qty
        _count, _needed, coins, packs = BOUNTY_PLAN[bounty.kind]
        fills = qty >= bounty.needed - bounty.filled
        entries.append(
            {
                "number": number,
                "bounty": bounty,
                "plan": plan,
                "qty": qty,
                "coins": coins * qty + (BOUNTY_FINISH_BONUS if fills else 0),
                "packs": packs * qty,
                "fills": fills,
                "row": row,
            }
        )
    for entry in entries:  # does it use up every copy of the club (all versions)?
        row = entry["row"]
        entry["everything"] = row is not None and taken_from_club.get(entry["bounty"].club_id, 0) >= row.count
    return entries


def bounty_plan_parts(plan: list) -> str:
    return ", ".join(f"{n}x {'Normal' if t == 'normal' else TIER_EMOJI[t] + ' ' + TIER_NAME[t]}" for t, n in plan)


def bounty_all_preview(entries: list) -> str:
    """The private preview of Sacrifice all: every club and how many copies of each version would go, then the totals."""
    coins = sum(e["coins"] for e in entries)
    packs = sum(e["packs"] for e in entries)
    qty = sum(e["qty"] for e in entries)
    fills = [e for e in entries if e["fills"]]
    head = "🩸 **Sacrifice all?** This gives every copy that counts for your bounties:\n"
    foot = f"\n**Total: {qty} cop{'y' if qty == 1 else 'ies'}** from **{len(entries)} club{'s' if len(entries) != 1 else ''}** → **{coins:,}** {money_name()}"
    if packs:
        foot += f" and **{packs}** 🌈 prismatic pack{'s' if packs != 1 else ''}"
    if fills:
        foot += f"\n✅ Fills **{len(fills)}** {'bounty' if len(fills) == 1 else 'bounties'}, so the total includes **+{BOUNTY_FINISH_BONUS * len(fills):,}** {money_name()} in bonuses."
    everything = [e["bounty"].club.name for e in entries if e["everything"]]
    if everything:
        foot += "\n⚠️ This uses up **all** your copies of: " + ", ".join(everything)
    foot += "\nThe copies are gone for good (the clubs go on sale as Dark Void ⛓️ in the Dark Void Market (/sacrifice market) once their bounty is over)."
    lines = []
    for e in entries:
        line = f"**{e['number']}. {e['bounty'].club.name}**: {bounty_plan_parts(e['plan'])} → **{e['coins']:,}**"
        if e["packs"]:
            line += f" + {e['packs']} 🌈"
        if e["fills"]:
            line += " ✅ fills it"
        lines.append(line)
    text = head + "\n".join(lines) + "\n" + foot
    while len(text) > 1950 and len(lines) > 1:  # (never likely: at most 10 bounties) keep it under Discord's limit
        lines.pop()
        text = head + "\n".join(lines) + "\n...and more\n" + foot
    return text


async def sacrifice_all_bounties(user_id: int, entries: list):
    """Do a Sacrifice all plan. Returns ([info of every bounty that got copies], [problems])."""
    results, problems = [], []
    for entry in entries:
        error, info = await sacrifice_everything(user_id, entry["bounty"].id, entry["plan"])
        if info is not None:
            results.append(info)
        if error:
            problems.append(f"**{entry['bounty'].club.name}**: {error}")
    return results, problems


def bounty_all_done_text(results: list, problems: list) -> str:
    """The private summary after Sacrifice all."""
    qty = sum(i["qty"] for i in results)
    coins = sum(i["coins"] for i in results)
    packs = sum(i["packs"] for i in results)
    text = f"🩸 You sacrificed **{qty} cop{'y' if qty == 1 else 'ies'}** from **{len(results)} club{'s' if len(results) != 1 else ''}** and got **{coins:,}** {money_name()}"
    if packs:
        text += f" and **{packs}** 🌈 prismatic pack{'s' if packs != 1 else ''} (open them in /{CLUB_GROUP} inventory)"
    text += "."
    lines = [f"• **{i['qty']}x {i['club'].name}** → {i['coins']:,}" + (" ✅ filled" if i["finished"] else "") for i in results]
    text += "\n" + "\n".join(lines)
    filled = [i["club"].name for i in results if i["finished"]]
    if filled:
        text += f"\n✅ Filled **{len(filled)}** {'bounty' if len(filled) == 1 else 'bounties'}: {', '.join(filled)}. The +{BOUNTY_FINISH_BONUS} bonuses are in the total."
    if problems:
        text += "\n⚠️ Not everything went through:\n" + "\n".join(problems)
    return text[:1990]


def bounty_page_of(bounty, page: int | None = None) -> int:
    """Which page (0, 1 or 2) a bounty is on."""
    for number, kinds in enumerate(BOUNTY_PAGES):
        if bounty.kind in kinds:
            return number
    return 0


def bounty_embed(bounties: list, selected: int | None, balance: int | None, page: int = 0) -> discord.Embed:
    lines = []
    for number, b in enumerate(bounties, start=1):
        if b.kind not in BOUNTY_PAGES[page]:
            continue
        pointer = "▶ " if b.id == selected else ""
        bar_len = 10
        filled = round(bar_len * b.filled / b.needed) if b.needed else 0
        bar = "█" * filled + "░" * (bar_len - filled)
        lines.append(
            f"{pointer}**{number}. {b.club.name}**  {BOUNTY_KIND_TEXT[b.kind]}\n"
            f"`{bar}` {b.filled}/{b.needed} • {bounty_reward_text(b.kind)}"
        )
    text = f"-# A bounty nobody gives a copy to for {BOUNTY_REFRESH_DAYS} days is replaced by a new one. {BOUNTY_PAGE_NAMES[page]}\n\n"
    text += "\n\n".join(lines) if lines else "No bounties right now."
    if balance is not None and settings.currency_name:
        text += f"\n\n💰 Your balance: **{balance:,}** {settings.currency_name}"
    embed = discord.Embed(title="🩸 The Sacrifice Altar", description=text, color=GOLD)
    embed.set_footer(text=f"Everyone fills the same bounties. Whoever gives the last copy that fills a bounty gets an extra +{BOUNTY_FINISH_BONUS} {money_name()}. Sacrificed copies go on sale as Dark Void ⛓️ in the Dark Void Market (/sacrifice market).")
    return embed


class BountyAmountModal(discord.ui.Modal, title="Sacrifice copies"):
    def __init__(self, view: "BountyView", bounty, tier: str, owned: int):
        super().__init__()
        self.view_ref = view
        self.bounty = bounty
        self.tier = tier
        self.owned = owned
        room = bounty.needed - bounty.filled
        self.amount = discord.ui.TextInput(label=f"How many? (you have {owned}, it needs {room} more)"[:45], default="1", min_length=1, max_length=3)
        self.add_item(self.amount)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            qty = int(str(self.amount.value).strip())
        except ValueError:
            await interaction.response.send_message("Please type a number.", ephemeral=True)
            return
        room = self.bounty.needed - self.bounty.filled
        qty = max(1, min(qty, self.owned, room))
        _count, _needed, coins, packs = BOUNTY_PLAN[self.bounty.kind]
        reward = f"**{coins * qty:,}** {money_name()}" + (f" and **{packs * qty}** 🌈 prismatic pack{'s' if packs * qty != 1 else ''}" if packs else "")
        version = "" if self.tier == "normal" else f" {TIER_EMOJI[self.tier]} {TIER_NAME[self.tier]}"
        text = (
            f"Sacrifice **{qty}x {self.bounty.club.name}**{version}?\n"
            f"You own **{self.owned}** of that version. You'll get {reward}.\n"
            "The copies are gone for good."
        )
        if qty >= self.owned and self.tier == "normal":
            text += "\n⚠️ That's all your copies of that version."

        async def do_it(button_interaction: discord.Interaction):
            error, info = await sacrifice_copies(interaction.user.id, self.bounty.id, self.tier, qty)
            if error:
                await button_interaction.edit_original_response(content=error)
                return
            await button_interaction.edit_original_response(content=bounty_done_text(info))
            await self.view_ref.refresh()
            await fire_quest(interaction.user.id, {"kind": "bounty_sacrifice", "qty": info["qty"], "finished": bool(info["finished"])}, button_interaction)

        await interaction.response.send_message(text, view=AuctionConfirmView(interaction.user.id, do_it, "Sacrifice", "🩸"), ephemeral=True)


class BountyTierPick(discord.ui.View):
    """For the special bounty: which version (prismatic, cosmic or eclipse) to give, when you have more than one."""

    def __init__(self, user_id: int, parent: "BountyView", bounty, owned: dict):
        super().__init__(timeout=60)
        self.user_id = user_id
        self.parent = parent
        self.bounty = bounty
        self.owned = owned
        for tier, amount in owned.items():
            button = discord.ui.Button(label=f"{TIER_NAME[tier]} (x{amount})", emoji=TIER_EMOJI[tier], style=discord.ButtonStyle.primary)
            button.callback = self.make_callback(tier)
            self.add_item(button)

    def make_callback(self, tier: str):
        async def callback(interaction: discord.Interaction):
            await interaction.response.send_modal(BountyAmountModal(self.parent, self.bounty, tier, self.owned[tier]))

        return callback

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.user_id


class BountyView(discord.ui.View):
    """/sacrifice altar: the running bounties. Pick one, then press Sacrifice."""

    def __init__(self, user_id: int, bounties: list):
        super().__init__(timeout=300)
        self.user_id = user_id
        self.bounties = bounties
        self.selected = bounties[0].id if bounties else None
        self.balance: int | None = None
        self.origin: discord.Interaction | None = None
        self.page = 0
        self.sync()

    def sync(self):
        chosen = next((b for b in self.bounties if b.id == self.selected), None)
        if chosen is not None:
            self.page = bounty_page_of(chosen)
        self.page_one.disabled = self.page == 0
        self.page_two.disabled = self.page == 1
        self.page_three.disabled = self.page == 2
        self.page_one.style = discord.ButtonStyle.primary if self.page == 0 else discord.ButtonStyle.secondary
        self.page_two.style = discord.ButtonStyle.primary if self.page == 1 else discord.ButtonStyle.secondary
        self.page_three.style = discord.ButtonStyle.primary if self.page == 2 else discord.ButtonStyle.secondary
        self.pick.options = [
            discord.SelectOption(
                label=f"{number}. {b.club.name}"[:100],
                value=str(b.id),
                description=f"{BOUNTY_KIND_TEXT[b.kind][2:]} • {b.filled}/{b.needed}"[:100],
                default=b.id == self.selected,
            )
            for number, b in enumerate(self.bounties, start=1)
        ] or [discord.SelectOption(label="-", value="0")]
        self.sacrifice.disabled = not self.bounties
        self.sacrifice_all.disabled = not self.bounties

    async def payload(self) -> dict:
        try:
            me, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            self.balance = int(me.money)
        except Exception:
            log.warning("Could not read the balance for the bounties", exc_info=True)
        embed = bounty_embed(self.bounties, self.selected, self.balance, self.page)
        files = []
        chosen = next((b for b in self.bounties if b.id == self.selected), None)
        if chosen is not None:
            try:
                data = await asyncio.to_thread(read_image, chosen.club)
                name = "bounty" + (os.path.splitext(chosen.club.image.name)[1] or ".png")
                embed.set_thumbnail(url=f"attachment://{name}")
                files.append(discord.File(io.BytesIO(data), filename=name))
            except Exception:
                log.exception("Could not load the bounty club picture")
        return {"embed": embed, "view": self, "attachments": files}

    async def refresh(self):
        """After a sacrifice: show the newest numbers."""
        if self.origin is None:
            return
        try:
            self.bounties = await ensure_bounties()
            if self.selected not in [b.id for b in self.bounties]:
                self.selected = self.bounties[0].id if self.bounties else None
            self.sync()
            await self.origin.edit_original_response(**await self.payload())
        except Exception:
            log.warning("Could not refresh the bounties", exc_info=True)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your sacrifice altar. Run /sacrifice altar yourself!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.origin is not None:
            try:
                await self.origin.edit_original_response(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.select(placeholder="Pick a bounty...", options=[discord.SelectOption(label="-", value="0")], row=0)
    async def pick(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.selected = int(select.values[0])
        self.sync()
        await interaction.response.edit_message(**await self.payload())

    @discord.ui.button(label=BOUNTY_PAGE_NAMES[0], style=discord.ButtonStyle.primary, row=2)
    async def page_one(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.go_page(interaction, 0)

    @discord.ui.button(label=BOUNTY_PAGE_NAMES[1], style=discord.ButtonStyle.secondary, row=2)
    async def page_two(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.go_page(interaction, 1)

    @discord.ui.button(label=BOUNTY_PAGE_NAMES[2], style=discord.ButtonStyle.secondary, row=2)
    async def page_three(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.go_page(interaction, 2)

    async def go_page(self, interaction: discord.Interaction, page: int):
        first = next((b for b in self.bounties if b.kind in BOUNTY_PAGES[page]), None)
        if first is not None:
            self.selected = first.id  # the first bounty of that page is picked
        self.sync()
        await interaction.response.edit_message(**await self.payload())

    @discord.ui.button(label="Sacrifice copies", emoji="🩸", style=discord.ButtonStyle.success, row=1)
    async def sacrifice(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.bounties = await ensure_bounties()
        bounty = next((b for b in self.bounties if b.id == self.selected), None)
        if bounty is None:
            self.selected = self.bounties[0].id if self.bounties else None
            self.sync()
            await interaction.response.edit_message(**await self.payload())
            await interaction.followup.send("That bounty is finished. A new one took its place.", ephemeral=True)
            return
        player, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
        row = await ClubOwnership.objects.filter(player=player, club_id=bounty.club_id).afirst()
        owned = bounty_copies(row, bounty.kind)
        if not owned:
            what = BOUNTY_KIND_TEXT[bounty.kind][2:].lower()
            await interaction.response.send_message(f"You don't have any {what} of **{bounty.club.name}** to give.", ephemeral=True)
            return
        if len(owned) == 1:
            tier, amount = next(iter(owned.items()))
            await interaction.response.send_modal(BountyAmountModal(self, bounty, tier, amount))
            return
        await interaction.response.send_message(
            f"Which version of **{bounty.club.name}** do you want to give?", view=BountyTierPick(self.user_id, self, bounty, owned), ephemeral=True
        )

    @discord.ui.button(label="Sacrifice all", emoji="🩸", style=discord.ButtonStyle.danger, row=1)
    async def sacrifice_all(self, interaction: discord.Interaction, button: discord.ui.Button):
        """Give every copy that counts for ANY of the running bounties (both pages). A private preview comes first; nothing happens until Confirm."""
        self.bounties = await ensure_bounties()
        entries = await sacrifice_plan_all(self.user_id, self.bounties)
        if not entries:
            await interaction.response.send_message("You don't have any copies that count for the bounties right now.", ephemeral=True)
            return
        view_ref = self

        async def do_it(button_interaction: discord.Interaction):
            fresh = await ensure_bounties()  # the board may have changed while the preview was open
            fresh_entries = await sacrifice_plan_all(interaction.user.id, fresh)
            wanted = {e["bounty"].id for e in entries}
            todo = [e for e in fresh_entries if e["bounty"].id in wanted]
            if not todo:
                await button_interaction.edit_original_response(content="Nothing was taken: those bounties changed or you no longer have the copies.")
                return
            results, problems = await sacrifice_all_bounties(interaction.user.id, todo)
            if not results:
                await button_interaction.edit_original_response(content="Nothing was taken.\n" + "\n".join(problems))
                return
            await button_interaction.edit_original_response(content=bounty_all_done_text(results, problems))
            await view_ref.refresh()
            await fire_quest(
                interaction.user.id,
                {"kind": "bounty_sacrifice", "qty": sum(i["qty"] for i in results), "finished": any(i["finished"] for i in results)},
                button_interaction,
            )

        await interaction.response.send_message(bounty_all_preview(entries), view=AuctionConfirmView(interaction.user.id, do_it, "Sacrifice all", "🩸"), ephemeral=True)


LAST_SOURCE_TEXT = {
    "catch": "(caught)", "pack": "(from a pack)", "club pass": "(from the club pass)", "shop": "(bought in the shop)",
    "spotlight token": "(spotlight token)", "puzzle": "(won in a puzzle)", "lottery": "(won in the lottery)",
    "scouting": "(found scouting)", "auction": "(won at auction)", "trade": "(from a trade)", "market": "(bought in the Dark Void Market)",
    "agent": "(signed from the Transfer Agent)",
}


async def collectors_with(target: Club, tier: str) -> int:
    """How many players own a club in one exact version."""
    rows = ClubOwnership.objects.filter(club=target)
    if tier in TIER_FIELD:
        rows = rows.filter(**{TIER_FIELD[tier] + "__gt": 0})
    else:
        rows = rows.filter(count__gt=F("shiny_count") + F("prismatic_count") + F("cosmic_count") + F("eclipse_count") + F("supernova_count") + F("darkvoid_count"))
    return await rows.acount()


async def build_club_info(user_id: int, target: Club, last: dict | None = None):
    """The card of /club info (and /club last): returns (embed, file or None). `last` is the gain /club last is showing."""
    player, _ = await Player.objects.aget_or_create(discord_id=user_id)
    row = await ClubOwnership.objects.filter(player=player, club=target).afirst()
    count = row.count if row else 0
    shiny = row.shiny_count if row else 0
    prismatic = row.prismatic_count if row else 0
    cosmic = row.cosmic_count if row else 0
    eclipse = row.eclipse_count if row else 0
    supernova = row.supernova_count if row else 0
    darkvoid = row.darkvoid_count if row else 0
    normal = max(0, count - shiny - prismatic - cosmic - eclipse - supernova - darkvoid)

    # A tier is only ticked if you hold a copy of that exact tier right now.
    copies = {"normal": normal, "shiny": shiny, "prismatic": prismatic, "cosmic": cosmic, "darkvoid": darkvoid, "eclipse": eclipse, "supernova": supernova}
    have = {tier: amount > 0 for tier, amount in copies.items()}
    icons = {"normal": "⚪", "shiny": "💎", "prismatic": "🌈", "cosmic": "🌌", "darkvoid": "⛓️", "eclipse": "🌑", "supernova": "🔮"}
    checklist = " ".join(
        f"{icons[tier]}{'✅' if have[tier] else '❌'}" + (f" (x{copies[tier]})" if copies[tier] >= 2 else "")  # the number of copies, from 2 up
        for tier in ("normal", "shiny", "prismatic", "cosmic", "darkvoid", "eclipse", "supernova")
    )

    top = best_tier(shiny, prismatic, cosmic, eclipse, supernova, darkvoid)
    shown = last["tier"] if last else top  # /club last draws the version that was gained
    found = await ClubOwnership.objects.filter(club=target).acount()
    collectors = await ClubOwnership.objects.values("player_id").distinct().acount()
    percent = round(found / collectors * 100, 1) if collectors else 0

    marks = ""
    if target.is_legacy:
        marks += f"{LEGACY_MARK} "
    if target.featured:
        marks += f"{FEATURED_MARK} "
    if target.is_secret:
        marks += f"{SECRET_MARK} "
    details = [f"Family: **{target.family.name}**" if target.family else "Family: none"]
    if row:
        details.append(f"Your copies: **x{count}**")
        crafted = (player.extra_data or {}).get(CRAFTS_KEY)
        crafted = int(crafted.get(str(target.id), 0) or 0) if isinstance(crafted, dict) else 0
        details.append(f"Times crafted: **{crafted}**")
    else:
        details.append("You haven't found this club yet.")
    if last:
        source = LAST_SOURCE_TEXT.get(last.get("source", ""), "")
        gained = f"🕒 Last gained: {icons.get(last['tier'], '⚪')} **{last['tier'].title()}** {source} <t:{last['at']}:R>"
        details.insert(0, gained.replace("  ", " "))
        exact = await collectors_with(target, last["tier"])
        details.append(f"👥 Caught by **{found}** collectors, **{exact}** of them with the {icons.get(last['tier'], '⚪')} {last['tier'].title()} version")
    embed = discord.Embed(
        title=f"{marks}{target.name}",
        description="\n".join(details) + "\n\n" + checklist,
    )
    embed.set_footer(text=f"Found by {found} of {collectors} collectors ({percent}%)")

    file = None
    try:
        data = await asyncio.to_thread(read_image, target)
        try:
            image = await load_sibling("derby").info_picture(user_id, target, data, club_kind(target, shown), shown, row)
        except Exception:
            log.exception("Could not draw the new club info picture, using the plain one")
            image = await asyncio.to_thread(build_spawn_image, data, club_kind(target, shown), shown)
        embed.set_image(url="attachment://info.png")
        file = discord.File(io.BytesIO(image), filename="info.png")
    except Exception:
        log.exception("Could not draw the club info image")
    return embed, file


class ClubGroup(commands.GroupCog, name=CLUB_GROUP):
    """Club commands."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="collection")
    @app_commands.describe(show="Which clubs to list (default: all)")
    @app_commands.choices(
        show=[
            app_commands.Choice(name="All clubs", value="all"),
            app_commands.Choice(name="Missing clubs", value="missing"),
            app_commands.Choice(name="Found clubs", value="owned"),
            app_commands.Choice(name="Duplicates (2 or more copies)", value="duplicates"),
            app_commands.Choice(name="Shiny, prismatic, cosmic and eclipse", value="special"),
        ]
    )
    async def collection(self, interaction: discord.Interaction, show: Optional[app_commands.Choice[str]] = None):
        """See which clubs you've found and which are still missing."""
        await interaction.response.defer()
        mode = show.value if show else "all"
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        album = await load_groups(player)
        clubs = album.clubs
        if not clubs:
            await interaction.followup.send("There are no clubs yet.")
            return

        club_ids = {club.id for club in clubs}
        legacy_ids = {club.id for club in clubs if club.is_legacy}

        def make_line(club: Club) -> str:
            marks = ""
            if club.is_legacy:
                marks += f"{LEGACY_MARK} "
            if club.featured:
                marks += f"{FEATURED_MARK} "
            if club.id not in album.owned_ids:
                return f"{marks}{MISSING_MARK} {club.name}"
            marks += tier_marks(*album.tiers.get(club.id, (0, 0, 0, 0, 0, 0)))
            copies = album.counts.get(club.id, 0)
            suffix = f" x{copies}" if copies > 1 else ""
            return f"{marks}{OWNED_MARK} {club.name}{suffix}"

        def keep(club: Club) -> bool:
            owned = club.id in album.owned_ids
            if mode == "missing":
                return not owned
            if mode == "owned":
                return owned
            if mode == "duplicates":
                return album.counts.get(club.id, 0) >= 2
            if mode == "special":
                return sum(album.tiers.get(club.id, (0, 0, 0, 0, 0, 0))) > 0
            return True

        text_groups = []
        group_logos = album.group_logos or [None] * len(album.groups)
        for (title, members, owned, total), group_logo in zip(album.groups, group_logos):
            shown = [club for club in members if keep(club)]
            if shown:
                lines = [make_line(club) for club in shown]
                if group_logo is not None:
                    lines.append(fragment_line(group_logo, album.fragments.get(group_logo.id, [])))
                text_groups.append((title, lines, owned, total))
        if not text_groups:
            await interaction.followup.send("No clubs match that filter yet.")
            return

        pages, family_pages = paginate(text_groups)
        view = CollectionView(
            interaction.user.id,
            pages,
            family_pages,
            len(album.owned_ids & club_ids),
            len(clubs),
            len(album.owned_ids & legacy_ids),
            len(legacy_ids),
            "Club collection" if mode == "all" else f"Club collection - {show.name}",
        )
        summary = fragment_summary(player.extra_data, album.logos)
        if summary:
            view.progress += "\n" + summary
        view.message = await interaction.followup.send(embed=view.make_embed(), view=view, wait=True)

    @app_commands.command(name="gallery")
    @app_commands.describe(
        show="Only show one version of the clubs, all together (the whole album if left empty)",
        user="Look at someone else's gallery instead of yours (filters work too)",
    )
    @app_commands.choices(show=[app_commands.Choice(name=(name if key == "legendaries" else f"{name} clubs"), value=key) for key, name, _emoji in GALLERY_FILTERS])
    async def gallery(self, interaction: discord.Interaction, show: app_commands.Choice[str] | None = None, user: discord.User | None = None):
        """See your clubs (or another player's) as a sticker album."""
        await interaction.response.defer()
        target = user or interaction.user
        if target.bot:
            await interaction.followup.send("Bots don't collect clubs.", ephemeral=True)
            return
        other = target.id != interaction.user.id
        player, _ = await Player.objects.aget_or_create(discord_id=target.id)  # anyone can look, no friend step and no privacy setting
        album = await load_groups(player)
        if not album.clubs:
            await interaction.followup.send("There are no clubs yet.")
            return
        owner = f"{target.display_name}'s" if other else "your"
        if show is not None:
            pages, family_pages, count = build_filtered_gallery(album, show.value)
            label = next(item for item in GALLERY_FILTERS if item[0] == show.value)
            if not pages:
                kind = "legendary" if show.value == "legendaries" else label[1].lower()
                who = f"{target.display_name} hasn't" if other else "You haven't"
                await interaction.followup.send(f"{who} got any {label[2]} {kind} clubs yet.")
                return
            album_title = clean_title((player.extra_data or {}).get(TITLE_KEY, ""))
            if not album_title:
                name = clean_title(target.display_name, 18)
                album_title = f"{name}'s album" if name else "My album"
            view = GalleryView(
                interaction.user.id, pages, family_pages, get_theme(player.extra_data), count, count, 0, 0, album.totals, album_title,
                progress=f"{label[2]} **{count}** {'legendary' if show.value == 'legendaries' else label[1].lower()} club{'s' if count != 1 else ''}, in the order of {owner} album",
            )
            embed, file = await view.render()
            view.message = await interaction.followup.send(embed=embed, file=file, view=view, wait=True)
            return

        club_ids = {club.id for club in album.clubs}
        legacy_ids = {club.id for club in album.clubs if club.is_legacy}
        frames = None
        try:
            keys = [key for key in FRAMES if key not in DEFAULT_FRAMES]
            locks = await frame_lock_map(player, keys)
            frames = [(key, locks.get(key) is None) for key in keys]
        except Exception:
            log.exception("Could not load the frame badges")
        pages, family_pages = build_gallery_pages(album, frames)

        album_title = clean_title((player.extra_data or {}).get(TITLE_KEY, ""))
        if not album_title:
            name = clean_title(target.display_name, 18)
            album_title = f"{name}'s album" if name else "My album"

        view = GalleryView(
            interaction.user.id,
            pages,
            family_pages,
            get_theme(player.extra_data),
            len(album.owned_ids & club_ids),
            len(album.clubs),
            len(album.owned_ids & legacy_ids),
            len(legacy_ids),
            album.totals,
            album_title,
        )
        try:
            view.progress += "\n" + load_sibling("levels").level_plain(player.extra_data)
        except Exception:
            log.exception("Could not add the level to the gallery")
        embed, file = await view.render()
        view.message = await interaction.followup.send(embed=embed, file=file, view=view, wait=True)

    @app_commands.command(name="level")
    async def level(self, interaction: discord.Interaction):
        """See your player level (every 50 clubs you catch is a level) and the next rewards."""
        try:
            await load_sibling("levels").show_level(interaction)
        except Exception:
            log.exception("Could not show the player level")
            if not interaction.response.is_done():
                await interaction.response.send_message("Something went wrong, please try again.", ephemeral=True)

    @app_commands.command(name="wheel")
    async def wheel(self, interaction: discord.Interaction):
        """Spin the lucky wheel: one free spin every day (UK midnight)."""
        try:
            await load_sibling("wheel").spin(interaction)
        except Exception:
            log.exception("Could not spin the wheel")
            try:
                if interaction.response.is_done():
                    await interaction.followup.send("Something went wrong, please try again.", ephemeral=True)
                else:
                    await interaction.response.send_message("Something went wrong, please try again.", ephemeral=True)
            except Exception:
                pass

    @app_commands.command(name="theme")
    @app_commands.describe(style="The look of your gallery and showcase")
    @app_commands.choices(style=[app_commands.Choice(name=name.title(), value=name) for name in THEMES])
    async def theme(self, interaction: discord.Interaction, style: app_commands.Choice[str]):
        """Choose the look of your gallery and showcase."""
        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            data = dict(player.extra_data or {})
            data[THEME_KEY] = style.value
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])
        await interaction.response.send_message(
            f"Theme set to **{style.name}**. Try /{CLUB_GROUP} gallery or /{CLUB_GROUP} showcase!", ephemeral=True
        )
        await fire_quest(interaction.user.id, {"kind": "theme"}, interaction)

    @app_commands.command(name="frame")
    @app_commands.describe(style="The frame around your showcase pictures (start typing to search)")
    async def frame(self, interaction: discord.Interaction, style: str):
        """Choose a frame for your showcase."""
        wanted = style.replace("🔒", "").strip().lower()
        key = style if style in FRAMES else next(
            (k for k, label in FRAMES.items() if wanted in (k, label.split(" (")[0].lower())), None
        )
        if key is None:
            await interaction.response.send_message(
                "I don't know that frame. Start typing and pick one from the list.", ephemeral=True
            )
            return
        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            reason = await frame_lock_reason(player, key)
            if reason:
                await interaction.response.send_message(f"🔒 That frame unlocks when you {reason}.", ephemeral=True)
                return
            data = dict(player.extra_data or {})
            data[FRAME_KEY] = key
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])
        await interaction.response.send_message(
            f"Frame set to **{FRAMES[key].split(' (')[0]}**. Try /{CLUB_GROUP} showcase!", ephemeral=True
        )
        await fire_quest(interaction.user.id, {"kind": "frame"}, interaction)

    @frame.autocomplete("style")
    async def frame_autocomplete(self, interaction: discord.Interaction, current: str):
        """Discord shows at most 25 choices, so the list is searchable. With nothing typed, pass-only frames you haven't earned are hidden."""
        text = current.strip().lower()
        hidden: set[str] = set()
        if not text:
            player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
            raw = ((player.extra_data or {}).get(QSTATS_KEY) if player else None)
            granted = raw.get("pass_frames") if isinstance(raw, dict) else None
            hidden = {key for key in PASS_FRAMES if not (isinstance(granted, list) and key in granted)}
        shown = [
            (key, label)
            for key, label in FRAMES.items()
            if not (key in hidden or (text and text not in label.lower() and text not in key))
        ][:25]
        locks: dict[str, str | None] = {}
        try:  # a lock icon in front of the frames you haven't unlocked (never how to unlock them)
            player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
            if player is not None:
                locks = await asyncio.wait_for(frame_lock_map(player, [key for key, _label in shown]), 2.0)
        except Exception:
            log.exception("Could not check which frames are locked")
        return [
            app_commands.Choice(name=(("🔒 " if locks.get(key) else "") + label)[:100], value=key) for key, label in shown
        ]

    @app_commands.command(name="title")
    @app_commands.describe(text="Your album title (leave empty to go back to the default)")
    async def title(self, interaction: discord.Interaction, text: app_commands.Range[str, 0, 24] = ""):
        """Set the title shown at the top of your gallery."""
        cleaned = clean_title(text)
        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            data = dict(player.extra_data or {})
            if cleaned:
                data[TITLE_KEY] = cleaned
            else:
                data.pop(TITLE_KEY, None)
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])
        if cleaned:
            message = f"Your album is now called **{cleaned}**. Open /{CLUB_GROUP} gallery to see it!"
        else:
            message = "Album title reset to the default."
        await interaction.response.send_message(message, ephemeral=True)
        if cleaned:
            await fire_quest(interaction.user.id, {"kind": "album"}, interaction)

    @app_commands.command(name="rankup")
    @app_commands.describe(
        club=f"{RANKUP_COST} normal copies make a 💎 shiny, {PRISMATIC_COST} shinies make a 🌈 prismatic"
    )
    async def rankup(self, interaction: discord.Interaction, club: str):
        """Turn copies of a club into a higher version."""
        club_part, _, target = club.partition(":")
        target = target or "shiny"
        if club_part == "all" and target in ("shiny", "prismatic"):  # rank up every club that has the spare copies
            player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
            plan = await rankup_plan(player, target) if player is not None else []
            if not plan:
                kind = "shiny" if target == "prismatic" else "normal"
                need = PRISMATIC_COST if target == "prismatic" else RANKUP_COST
                await interaction.response.send_message(
                    f"None of your clubs has {need} spare {kind} copies. Copies that are up for auction can't be used.", ephemeral=True
                )
                return
            await interaction.response.send_message(rankup_plan_text(plan, target), view=RankupAllView(interaction.user.id, target), ephemeral=True)
            return
        try:
            club_id = int(club_part)
        except ValueError:
            club_id = None
        if club_id is None or target not in ("shiny", "prismatic"):
            await interaction.response.send_message(
                "Please pick a club from the list that appears as you type.", ephemeral=True
            )
            return

        player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
        owned = None
        in_auctions = 0
        if player is not None:
            rows = ClubOwnership.objects.filter(player=player, club_id=club_id, club__enabled=True)
            in_auctions = (await listed_copies(player, club_id)).get((club_id, "shiny" if target == "prismatic" else "normal"), 0)
            if target == "prismatic":
                rows = rows.filter(shiny_count__gte=PRISMATIC_COST + in_auctions)
            else:
                rows = rows.filter(
                    count__gte=F("shiny_count") + F("prismatic_count") + F("cosmic_count") + F("eclipse_count") + F("supernova_count") + F("darkvoid_count") + RANKUP_COST + in_auctions
                )
            owned = await rows.select_related("club").afirst()
        if owned is None:
            if target == "prismatic":
                text = f"You need at least {PRISMATIC_COST} shiny copies of a club to make it prismatic."
            else:
                text = f"You need at least {RANKUP_COST} normal copies of a club to rank it up."
            if in_auctions:
                text += " Copies that are up for auction can't be used."
            await interaction.response.send_message(text, ephemeral=True)
            return

        view = RankupView(interaction.user.id, club_id, target)
        if target == "prismatic":
            text = (
                f"Rank up **{owned.club.name}**? This uses {PRISMATIC_COST} of your {owned.shiny_count} shiny 💎 "
                "copies and gives you a prismatic 🌈 version."
            )
        else:
            normal = owned.count - owned.shiny_count - owned.prismatic_count - owned.cosmic_count - owned.eclipse_count - owned.supernova_count - owned.darkvoid_count
            text = (
                f"Rank up **{owned.club.name}**? This uses {RANKUP_COST} of your {normal} normal copies "
                "and gives you a shiny 💎 version."
            )
        await interaction.response.send_message(text, view=view, ephemeral=True)

    @rankup.autocomplete("club")
    async def rankup_autocomplete(self, interaction: discord.Interaction, current: str):
        player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
        if player is None:
            return []
        owned = ClubOwnership.objects.filter(player=player, club__enabled=True).filter(
            Q(count__gte=F("shiny_count") + F("prismatic_count") + F("cosmic_count") + F("eclipse_count") + F("supernova_count") + F("darkvoid_count") + RANKUP_COST)
            | Q(shiny_count__gte=PRISMATIC_COST)
        )
        if current:
            owned = owned.filter(club__name__icontains=current)
        rows = [row async for row in owned.select_related("club").order_by("club__name")[:25]]
        choices = []
        if not current or "all" in current.lower():  # the "every club" choices go first
            for target, emoji in (("shiny", "💎"), ("prismatic", "🌈")):
                plan = await rankup_plan(player, target)
                if plan:
                    ranks = sum(times for _, times in plan)
                    choices.append(
                        app_commands.Choice(name=f"All clubs -> {emoji} {target} ({ranks} rank-up{'s' if ranks != 1 else ''}, {len(plan)} clubs)"[:100], value=f"all:{target}")
                    )
        for row in rows:
            normal = row.count - row.shiny_count - row.prismatic_count - row.cosmic_count - row.eclipse_count - row.supernova_count - row.darkvoid_count
            if normal >= RANKUP_COST:
                choices.append(
                    app_commands.Choice(
                        name=f"{row.club.name} -> 💎 shiny ({normal} normal copies)"[:100],
                        value=f"{row.club_id}:shiny",
                    )
                )
            if row.shiny_count >= PRISMATIC_COST:
                choices.append(
                    app_commands.Choice(
                        name=f"{row.club.name} -> 🌈 prismatic ({row.shiny_count} shinies)"[:100],
                        value=f"{row.club_id}:prismatic",
                    )
                )
        return choices[:25]

    @app_commands.command(name="resetprogress")
    @app_commands.describe(user="Whose club progress to wipe")
    async def resetprogress(self, interaction: discord.Interaction, user: discord.User):
        """Admins only: wipe a player's clubs and give coins back for every copy."""
        if not await is_admin(interaction):
            await interaction.response.send_message("Only admins can use this command.", ephemeral=True)
            return

        player = await Player.objects.filter(discord_id=user.id).afirst()
        totals = None
        if player is not None:
            totals = await ClubOwnership.objects.filter(player=player).aaggregate(
                clubs=Count("id"), copies=Sum("count")
            )
        if not totals or not totals["clubs"]:
            await interaction.response.send_message(f"{user.display_name} has no clubs to wipe.", ephemeral=True)
            return

        coins = (totals["copies"] or 0) * RESET_COINS_PER_COPY
        refund = f" They will get {coins} {settings.currency_name} back." if settings.currency_name else ""
        await interaction.response.send_message(
            f"Wipe **{user.display_name}**'s club progress? That removes {totals['clubs']} clubs "
            f"({totals['copies'] or 0} copies), their favourites and their unlocked frames.{refund}\n"
            "This can't be undone.",
            view=ResetView(interaction.user.id, user),
            ephemeral=True,
        )

    @app_commands.command(name="help")
    async def help_command(self, interaction: discord.Interaction):
        """See every command of the Clubs Dex, sorted into categories."""
        admin = await is_admin(interaction)
        pages = help_pages(list(interaction.client.tree.walk_commands()), admin)
        view = HelpView(interaction.user.id, pages)
        await interaction.response.send_message(embed=view.overview(), view=view, ephemeral=True)

    @app_commands.command(name="info")
    @app_commands.describe(club="The club you want to look at")
    async def info(self, interaction: discord.Interaction, club: str):
        """See a club's picture, which versions you have, and how many players found it."""
        try:
            club_id = int(club)
        except ValueError:
            await interaction.response.send_message(
                "Please pick a club from the list that appears as you type.", ephemeral=True
            )
            return

        await interaction.response.defer()
        target = await Club.objects.filter(
            Q(is_secret=False) | Q(ownerships__player__discord_id=interaction.user.id), id=club_id, enabled=True
        ).select_related("family").afirst()
        if target is None:
            await interaction.followup.send("I couldn't find that club.")
            return

        embed, file = await build_club_info(interaction.user.id, target)
        if file is not None:
            await interaction.followup.send(embed=embed, file=file)
        else:
            await interaction.followup.send(embed=embed)
        await fire_quest(interaction.user.id, {"kind": "info", "club_id": club_id}, interaction)

    @info.autocomplete("club")
    async def info_autocomplete(self, interaction: discord.Interaction, current: str):
        clubs = Club.objects.filter(Q(is_secret=False) | Q(ownerships__player__discord_id=interaction.user.id), enabled=True).distinct()
        if current:
            clubs = clubs.filter(name__icontains=current)
        rows = [club async for club in clubs.order_by("name")[:25]]
        return [app_commands.Choice(name=club.name[:100], value=str(club.id)) for club in rows]

    @app_commands.command(name="last")
    async def last(self, interaction: discord.Interaction):
        """See the last club you gained, with the version you got, like /club info."""
        await interaction.response.defer()
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        row = (
            await ClubOwnership.objects.filter(player=player, club__enabled=True)
            .select_related("club", "club__family")
            .annotate(when=Coalesce("last_gained_at", "obtained_at"))
            .order_by("-when", "-id")
            .afirst()
        )
        if row is None:
            await interaction.followup.send("You haven't found any clubs yet.")
            return
        if row.last_gained_at:
            tier, source, when = (row.last_tier or "normal"), row.last_source, row.last_gained_at
        else:  # found before /club last existed: show the best version you have
            tier = best_tier(row.shiny_count, row.prismatic_count, row.cosmic_count, row.eclipse_count, row.supernova_count, row.darkvoid_count)
            source, when = "", row.obtained_at
        embed, file = await build_club_info(interaction.user.id, row.club, last={"tier": tier, "source": source, "at": int(when.timestamp())})
        if file is not None:
            await interaction.followup.send(embed=embed, file=file)
        else:
            await interaction.followup.send(embed=embed)

    @app_commands.command(name="shop")
    async def shop(self, interaction: discord.Interaction):
        """Buy packs, spotlight clubs, tokens, logo fragments and the Penalty Pass, and open your stored packs."""
        if not settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        try:
            spotlights = await load_spotlights()
        except Exception:
            log.exception("Could not load the spotlight clubs")
            spotlights = []
        view = ShopView(interaction.user.id, player.money, player.extra_data, spotlights, await load_shop_catalog())
        view.caps = await derby_caps(player.extra_data)
        view.sync()
        await interaction.response.send_message(embed=view.make_embed(), view=view)
        view.origin = interaction

    @app_commands.command(name="lottery")
    async def lottery(self, interaction: discord.Interaction):
        """Pick a box for a chance at a random club. Pay with coins or a ticket from the shop."""
        if not settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        view = LotteryMenuView(interaction.user.id, player.money, player.extra_data)
        await interaction.response.send_message(embed=view.make_embed(), view=view)
        view.message = await interaction.original_response()

    @app_commands.command(name="coindrop")
    async def coindrop(self, interaction: discord.Interaction):
        """Drop a coin down the board and win a multiplier of your bet. Once an hour."""
        await load_sibling("coindrop").start(interaction)

    @app_commands.command(name="pass")
    async def club_pass(self, interaction: discord.Interaction):
        """See the club pass, claim your rewards and collect any you missed from earlier passes."""
        await interaction.response.defer()
        delivered = []
        try:
            delivered = await collect_pass_rewards(interaction.user.id, active=False)
        except Exception:
            log.exception("Could not deliver earlier club pass rewards")
        overview = await pass_overview(interaction.user.id)
        theme = overview["theme"] if overview is not None else get_theme(None)
        if overview is None:
            await interaction.followup.send("There's no club pass right now.")
        else:
            embed, file = await render_pass_menu(overview)
            view = PassView(interaction.user.id, len(overview["state"]["ready"]))
            kwargs = {"embed": embed, "view": view, "wait": True}
            if file is not None:
                kwargs["file"] = file
            view.message = await interaction.followup.send(**kwargs)
        if delivered:
            await send_pass_rewards(interaction, delivered, theme, old=True)
            xp = pass_xp_of(delivered)
            if xp:
                await fire_quest(interaction.user.id, {"kind": "pass_claim", "xp": xp}, interaction)

    @app_commands.command(name="puzzle")
    async def puzzle(self, interaction: discord.Interaction):
        """Solve a logo puzzle to win the club. A new one every 15 minutes."""
        now = timezone.now()
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        existing = read_puzzle_state(player.extra_data)
        if existing is not None and now - existing[1] < PUZZLE_COOLDOWN and existing[0]["status"] != "active":
            ready = int((existing[1] + PUZZLE_COOLDOWN).timestamp())
            result = "solved" if existing[0]["status"] == "won" else "used up your tries on"
            await interaction.response.send_message(
                f"You already {result} this puzzle. Your next one is ready <t:{ready}:R>.", ephemeral=True
            )
            return
        await interaction.response.defer()

        resumed = False
        expired = False
        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            existing = read_puzzle_state(player.extra_data)
            club = data = state = started = None
            if existing is not None and now - existing[1] < PUZZLE_COOLDOWN and existing[0]["status"] == "active":
                state, started = dict(existing[0]), existing[1]
                resumed = True
                club = await Club.objects.filter(id=state["club_id"], enabled=True).afirst()
                if club is not None:
                    data = await asyncio.to_thread(read_image, club)
            elif existing is not None and existing[0]["status"] == "active":
                expired = True
            if club is None:  # a new puzzle: one completely random club
                resumed = False
                ids = [club_id async for club_id in Club.objects.filter(enabled=True, is_secret=False).values_list("id", flat=True)]
                order = None
                for _attempt in range(6):
                    if not ids:
                        break
                    club = await Club.objects.aget(id=random.choice(ids))
                    try:
                        data = await asyncio.to_thread(read_image, club)
                        order = await asyncio.to_thread(make_puzzle, data)
                        break
                    except Exception:
                        log.exception("Could not use %s for the puzzle", club.name)
                        club = None
                if club is None or order is None:
                    await interaction.followup.send("I couldn't set up a puzzle right now. Try again in a moment.")
                    return
                started = now
                state = {"club_id": club.id, "started": now.isoformat(), "tries": 0, "status": "active", "order": order}
                extra = dict(player.extra_data or {})
                extra[PUZZLE_KEY] = state
                player.extra_data = extra
                await player.asave(update_fields=["extra_data"])

        view = PuzzleView(interaction.user.id, club, data, state, started)
        image = await asyncio.to_thread(render_puzzle, data, state["order"], PUZZLE_REVEAL[state["tries"]])
        filename = f"puzzle_{state['tries']}.png"
        note = "▶️ Picking up where you left off." if resumed else (
            "⌛ Your last puzzle ran out of time." if expired else ""
        )
        embed = puzzle_embed(club, state, started, note)
        embed.set_image(url=f"attachment://{filename}")
        view.message = await interaction.followup.send(
            embed=embed, file=discord.File(io.BytesIO(image), filename=filename), view=view, wait=True
        )

    @app_commands.command(name="puzzle-hard")
    async def hardpuzzle(self, interaction: discord.Interaction):
        """A harder puzzle: 2 blurry squares, one guess, part of the name is enough. New one every 30 minutes."""
        now = timezone.now()
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        existing = read_puzzle_state(player.extra_data, HARDPUZZLE_KEY)
        if existing is not None and now - existing[1] < HARDPUZZLE_COOLDOWN and existing[0]["status"] != "active":
            ready = int((existing[1] + HARDPUZZLE_COOLDOWN).timestamp())
            result = "solved" if existing[0]["status"] == "won" else "used your guess on"
            await interaction.response.send_message(
                f"You already {result} this hard puzzle. Your next one is ready <t:{ready}:R>.", ephemeral=True
            )
            return
        await interaction.response.defer()

        resumed = False
        expired = False
        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            existing = read_puzzle_state(player.extra_data, HARDPUZZLE_KEY)
            club = data = state = started = None
            if existing is not None and now - existing[1] < HARDPUZZLE_COOLDOWN and existing[0]["status"] == "active":
                state, started = dict(existing[0]), existing[1]
                resumed = True
                club = await Club.objects.filter(id=state["club_id"], enabled=True).afirst()
                if club is not None:
                    data = await asyncio.to_thread(read_image, club)
            elif existing is not None and existing[0]["status"] == "active":
                expired = True
            if club is None:  # a new hard puzzle: one completely random club
                resumed = False
                ids = [club_id async for club_id in Club.objects.filter(enabled=True, is_secret=False).values_list("id", flat=True)]
                order = None
                for _attempt in range(6):
                    if not ids:
                        break
                    club = await Club.objects.aget(id=random.choice(ids))
                    try:
                        data = await asyncio.to_thread(read_image, club)
                        order = (await asyncio.to_thread(make_puzzle, data))[:HARDPUZZLE_SQUARES]
                        break
                    except Exception:
                        log.exception("Could not use %s for the hard puzzle", club.name)
                        club = None
                if club is None or order is None:
                    await interaction.followup.send("I couldn't set up a puzzle right now. Try again in a moment.")
                    return
                started = now
                state = {"club_id": club.id, "started": now.isoformat(), "tries": 0, "status": "active", "order": order}
                extra = dict(player.extra_data or {})
                extra[HARDPUZZLE_KEY] = state
                player.extra_data = extra
                await player.asave(update_fields=["extra_data"])

        view = HardPuzzleView(interaction.user.id, club, data, state, started)
        image = await asyncio.to_thread(render_puzzle, data, state["order"], HARDPUZZLE_SQUARES, False, HARDPUZZLE_BLUR)
        filename = "hardpuzzle.png"
        note = "▶️ Picking up where you left off." if resumed else (
            "⌛ Your last hard puzzle ran out of time." if expired else ""
        )
        embed = hardpuzzle_embed(club, state, started, note)
        embed.set_image(url=f"attachment://{filename}")
        view.message = await interaction.followup.send(
            embed=embed, file=discord.File(io.BytesIO(image), filename=filename), view=view, wait=True
        )

    @app_commands.command(name="scout")
    async def scout(self, interaction: discord.Interaction):
        """Send scouts to a league: Normal (free), Gold or Interstellar (cosmic to supernova clubs)."""
        await scout_command(interaction)

    @app_commands.command(name="quickmatch")
    @app_commands.describe(friend="Challenge a friend. Leave empty to play against the bot")
    async def quickmatch(self, interaction: discord.Interaction, friend: Optional[discord.User] = None):
        """Attack and defend with left, centre or right. Beat the bot or a friend for a club pack."""
        await quickmatch_command(interaction, friend)

    @app_commands.command(name="leaderboards")
    async def leaderboard(self, interaction: discord.Interaction):
        """See who has the most clubs: total, different, normal, legacy, shiny and every special version."""
        await interaction.response.defer()
        boards = await load_club_boards()
        view = ClubBoardView(interaction.user.id, boards)
        view.message = await interaction.followup.send(
            embed=view.make_embed(), view=view, wait=True, allowed_mentions=discord.AllowedMentions.none()
        )

    @app_commands.command(name="inventory")
    async def inventory(self, interaction: discord.Interaction):
        """See what you have stored, open packs and use lottery tickets, and see your most caught clubs."""
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        view = InventoryView(interaction.user.id, player.money, player.extra_data)
        await interaction.response.send_message(embed=await view.make_embed(), view=view)
        view.origin = interaction

    @app_commands.command(name="favourite")
    @app_commands.describe(slot="Which favourite slot to fill (1-3)", club="One of the clubs you have found")
    async def favourite(self, interaction: discord.Interaction, slot: app_commands.Range[int, 1, 3], club: str):
        """Pick one of your found clubs as a favourite."""
        try:
            club_id = int(club)
        except ValueError:
            await interaction.response.send_message(
                "Please pick a club from the list that appears as you type.", ephemeral=True
            )
            return

        is_new_favourite = False
        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            owned = (
                await ClubOwnership.objects.filter(player=player, club_id=club_id, club__enabled=True)
                .select_related("club")
                .afirst()
            )
            if owned is None:
                await interaction.response.send_message("You haven't found that club yet.", ephemeral=True)
                return

            data = dict(player.extra_data or {})
            raw = data.get(FAVOURITES_KEY, [])
            stored = list(raw) if isinstance(raw, list) else []
            stored = stored[:FAVOURITE_SLOTS]
            stored += [None] * (FAVOURITE_SLOTS - len(stored))

            if club_id in stored and stored.index(club_id) != slot - 1:
                await interaction.response.send_message(
                    f"**{owned.club.name}** is already in slot {stored.index(club_id) + 1}.", ephemeral=True
                )
                return

            is_new_favourite = club_id not in stored
            stored[slot - 1] = club_id
            data[FAVOURITES_KEY] = stored
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])

        await interaction.response.send_message(
            f"Slot {slot} is now **{owned.club.name}**. Use /{CLUB_GROUP} showcase to show it off!", ephemeral=True
        )
        if is_new_favourite:
            await fire_quest(interaction.user.id, {"kind": "favourite_new"}, interaction)

    @favourite.autocomplete("club")
    async def favourite_autocomplete(self, interaction: discord.Interaction, current: str):
        player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
        if player is None:
            return []
        owned = ClubOwnership.objects.filter(player=player, club__enabled=True)
        if current:
            owned = owned.filter(club__name__icontains=current)
        rows = [row async for row in owned.select_related("club").order_by("club__name")[:25]]
        return [app_commands.Choice(name=row.club.name[:100], value=str(row.club_id)) for row in rows]

    @app_commands.command(name="showcase")
    async def showcase(self, interaction: discord.Interaction):
        """Show off your favourite clubs."""
        await interaction.response.defer()
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        raw = (player.extra_data or {}).get(FAVOURITES_KEY, [])
        stored = list(raw) if isinstance(raw, list) else []
        stored = stored[:FAVOURITE_SLOTS]
        stored += [None] * (FAVOURITE_SLOTS - len(stored))
        ids = [value for value in stored if isinstance(value, int)]
        if not ids:
            await interaction.followup.send(
                f"You haven't picked any favourites yet. Use /{CLUB_GROUP} favourite to choose up to {FAVOURITE_SLOTS}."
            )
            return

        found = {
            row.club_id: (row.club, best_tier(row.shiny_count, row.prismatic_count, row.cosmic_count, row.eclipse_count, row.supernova_count, row.darkvoid_count))
            async for row in ClubOwnership.objects.filter(
                player=player, club_id__in=ids, club__enabled=True
            ).select_related("club")
        }

        slots = []
        lines = []
        for position, value in enumerate(stored):
            entry = found.get(value) if isinstance(value, int) else None
            if entry is None:
                slots.append(None)
                lines.append(f"**{position + 1}.** Empty slot")
                continue
            club, tier = entry
            try:
                data = await asyncio.to_thread(read_image, club)
            except Exception:
                log.exception("Could not load the image for club %s", club.name)
                data = None
            slots.append((club.name, data, tier))
            marks = club_mark(club)
            if tier != "normal":
                marks += f"({TIER_EMOJI[tier]}) "
            lines.append(f"**{position + 1}.** {marks}{club.name}")

        frame = (player.extra_data or {}).get(FRAME_KEY, "none")
        if frame not in FRAMES:
            frame = "none"
        image = await asyncio.to_thread(build_showcase, slots, get_theme(player.extra_data), frame)
        level_text = ""
        try:
            level_text = load_sibling("levels").level_line(player.extra_data) + "\n\n"
        except Exception:
            log.exception("Could not add the level to the showcase")
        embed = discord.Embed(
            title=f"{interaction.user.display_name}'s favourite clubs",
            description=level_text + "\n".join(lines),
        )
        embed.set_image(url="attachment://showcase.png")
        await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(image), filename="showcase.png"))


def board_int(value) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


async def load_penalty_board() -> list[dict]:
    """Everyone who has played a penalty mode: best endless streak, bot/friend/goalkeeper record and goalkeeper saves."""
    rows = [
        row
        async for row in Player.objects.filter(
            Q(extra_data__has_key=ENDLESS_BEST_KEY) | Q(extra_data__has_key=STATS_KEY) | Q(extra_data__has_key=QSTATS_KEY)
        ).values_list("discord_id", "extra_data")
    ]
    entries = []
    for discord_id, data in rows:
        wins, played = penalty_record(data)
        saves, games = keeper_totals(data)
        entries.append(
            {
                "id": discord_id,
                "streak": board_int((data or {}).get(ENDLESS_BEST_KEY, 0)),
                "wins": wins,
                "played": played,
                "saves": saves,
                "keeper_games": games,
            }
        )
    return entries


BOARD_PAGES = (("endless", "🔥 Endless"), ("winrate", "🏆 Win rate"), ("keeper", "🧤 Goalkeeper"))
BOARD_MEDALS = ("🥇", "🥈", "🥉")


def board_embed(entries: list[dict], page: str) -> discord.Embed:
    """One page of /penalty leaderboards: "endless", "winrate" or "keeper"."""
    if page == "endless":
        ranked = sorted((e for e in entries if e["streak"] > 0), key=lambda e: (e["streak"], e["wins"]), reverse=True)
        title, empty = "🔥 Endless leaderboard", "Nobody has a streak yet. Try /penalty endless!"
        lines = [(e, f"best streak **{e['streak']}**") for e in ranked[:10]]
        footer = "Ranked by longest streak in /penalty endless"
    elif page == "winrate":
        ranked = sorted(
            (e for e in entries if e["played"] >= LEADERBOARD_MIN_GAMES),
            key=lambda e: (e["wins"] / e["played"], e["played"]),
            reverse=True,
        )
        title, empty = "🏆 Win rate leaderboard", f"Nobody has played {LEADERBOARD_MIN_GAMES} games yet."
        lines = [(e, f"**{record_text(e['wins'], e['played'])}**") for e in ranked[:10]]
        footer = f"Needs {LEADERBOARD_MIN_GAMES}+ games • counts /penalty bot, friend and goalkeeper games"
    else:
        ranked = sorted((e for e in entries if e["saves"] > 0), key=lambda e: (e["saves"], -e["keeper_games"]), reverse=True)
        title, empty = "🧤 Goalkeeper leaderboard", "Nobody has made a save yet. Try /penalty goalkeeper!"
        lines = [(e, f"**{e['saves']}** save{'s' if e['saves'] != 1 else ''} in {e['keeper_games']} game{'s' if e['keeper_games'] != 1 else ''}") for e in ranked[:10]]
        footer = "Most saves overall in /penalty goalkeeper"
    text = []
    for index, (entry, detail) in enumerate(lines):
        marker = BOARD_MEDALS[index] if index < 3 else f"**{index + 1}.**"
        text.append(f"{marker} <@{entry['id']}> - {detail}")
    embed = discord.Embed(title=title, description="\n".join(text) if text else empty)
    embed.set_footer(text=footer)
    return embed


class PenaltyBoardView(discord.ui.View):
    """/penalty leaderboards: one page for endless streaks, one for win rate and one for goalkeeper saves."""

    def __init__(self, user_id: int, entries: list[dict], page: str = "endless"):
        super().__init__(timeout=180)
        self.user_id = user_id
        self.entries = entries
        self.page = page
        self.message = None
        self.buttons = {}
        for key, label in BOARD_PAGES:
            button = discord.ui.Button(label=label.split(" ", 1)[1], emoji=label.split(" ", 1)[0], style=discord.ButtonStyle.secondary)
            button.callback = self.make_callback(key)
            self.buttons[key] = button
            self.add_item(button)
        self.sync()

    def sync(self):
        for key, button in self.buttons.items():
            button.disabled = key == self.page
            button.style = discord.ButtonStyle.primary if key == self.page else discord.ButtonStyle.secondary

    def make_embed(self) -> discord.Embed:
        return board_embed(self.entries, self.page)

    def make_callback(self, key: str):
        async def callback(interaction: discord.Interaction):
            self.page = key
            self.sync()
            await interaction.response.edit_message(embed=self.make_embed(), view=self)

        return callback

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("Run /penalty leaderboards yourself to flip through the pages!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


def qm_wait(extra_data):
    """When this player may play a quick match again, or None if they may play now."""
    raw = (extra_data or {}).get(QM_KEY)
    if not raw:
        return None
    try:
        ready = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return ready if ready > timezone.now() else None


def with_qm_cooldown(extra_data) -> dict:
    data = dict(extra_data or {})
    data[QM_KEY] = (timezone.now() + QM_COOLDOWN).isoformat()
    return data


QM_ACTIVE: dict[int, float] = {}  # players in a match right now -> when it started


def qm_busy(user_id: int) -> bool:
    started = QM_ACTIVE.get(user_id)
    if started is None:
        return False
    if time.monotonic() - started > QM_ACTIVE_LIMIT:
        QM_ACTIVE.pop(user_id, None)
        return False
    return True


def qm_bot_pick(bot_attacks: bool, history, rng=random) -> str:
    """The bot's pick. Random, but once it has seen a few of your picks it leans slightly against your favourite one.

    `history` is what the player picked in the role they have now (guarding when the bot attacks, attacking when it defends).
    """
    weights = {direction: 1.0 for direction in QM_DIRS}
    history = list(history)
    if len(history) >= QM_BOT_MIN_HISTORY:
        favourite = max(QM_DIRS, key=lambda direction: (history.count(direction), -QM_DIRS.index(direction)))
        if bot_attacks:
            weights[favourite] -= QM_BOT_LEAN  # it tries to go where you usually don't guard
        else:
            weights[favourite] += QM_BOT_LEAN  # it tries to guard where you usually attack
    return rng.choices(QM_DIRS, weights=[weights[d] for d in QM_DIRS])[0]


class QuickMatchEngine:
    """The rules of a quick match, with no Discord in it. Player 0 and player 1; one of them attacks at a time."""

    def __init__(self, mode: str = QUICKMATCH_DEFAULT_MODE, first_attacker: int = 0):
        self.mode = mode
        self.rules = QUICKMATCH_MODES[mode]
        self.scores = [0, 0]
        self.attacks = [0, 0]  # attacks each player has finished
        self.attacker = first_attacker
        self.step = 0  # steps the current attack has won so far
        self.over = False
        self.winner: int | None = None  # None with over=True means a draw

    @property
    def defender(self) -> int:
        return 1 - self.attacker

    def play(self, attack_pick: str, defend_pick: str) -> dict:
        """Play one round. Different picks move the attack on a step; the same pick means the defender intercepts.

        Returns {"outcome": "step" | "goal" | "intercept", "attacker": index, "step": steps won in this attack}.
        """
        attacker = self.attacker
        if attack_pick != defend_pick:
            self.step += 1
            outcome = "goal" if self.step >= self.rules["steps"] else "step"
        else:
            outcome = "intercept"
        info = {"outcome": outcome, "attacker": attacker, "step": self.step}
        if outcome == "goal":
            self.scores[attacker] += 1
        if outcome != "step":
            self.attacks[attacker] += 1
            self.attacker = 1 - attacker
            self.step = 0
            self._check_end()
        return info

    def _check_end(self):
        for index in (0, 1):
            if self.scores[index] >= self.rules["goals_to_win"]:
                self.over, self.winner = True, index
                return
        if min(self.attacks) >= self.rules["max_attacks"]:
            self.over = True
            self.winner = None if self.scores[0] == self.scores[1] else (0 if self.scores[0] > self.scores[1] else 1)


class QuickMatchBot:
    """Stands in for the second player of a quick match against the bot (id 0 means "not a real player")."""

    id = 0
    display_name = "The bot"
    mention = "**The bot**"


def qm_bar(done: int, total: int) -> str:
    return "▰" * done + "▱" * (total - done)


class QuickMatchPickView(discord.ui.View):
    """The private Left / Centre / Right buttons of a friend quick match."""

    def __init__(self, match: "QuickMatchView", user_id: int, round_id: int):
        super().__init__(timeout=QM_PICK_TIME + 5)
        self.match = match
        self.user_id = user_id
        self.round_id = round_id
        for direction in QM_DIRS:
            button = discord.ui.Button(label=QM_LABEL[direction], emoji=QM_EMOJI[direction], style=discord.ButtonStyle.primary)
            button.callback = self.make_callback(direction)
            self.add_item(button)

    def make_callback(self, direction: str):
        async def callback(interaction: discord.Interaction):
            await self.match.submit(interaction, self.user_id, direction, self.round_id, private=True)

        return callback


class QuickMatchView(discord.ui.View):
    """A quick match against the bot or a friend. Both pick in secret; different picks move the attack on."""

    def __init__(self, players, vs_bot: bool, mode: str = QUICKMATCH_DEFAULT_MODE):
        super().__init__(timeout=None)
        self.players = list(players)  # [player 0, player 1]; the bot has id 0
        self.vs_bot = vs_bot
        self.mode = mode
        first = random.randrange(2)
        self.engine = QuickMatchEngine(mode, first)
        self.first = first
        self.round_id = 0
        self.picks: dict[int, str] = {}
        self.auto: set[int] = set()
        self.misses = {player.id: 0 for player in self.players}
        self.habits = {"attack": [], "defend": []}  # what the human (player 0) picked in each role, for the bot
        self.last = ""
        self.resolving = False
        self.finished = False
        self.message = None
        self.timer = None
        self.last_interaction = None
        if vs_bot:
            self.remove_item(self.pick_button)
            self.direct_buttons = {}
            for direction in QM_DIRS:
                button = discord.ui.Button(label=QM_LABEL[direction], emoji=QM_EMOJI[direction], style=discord.ButtonStyle.primary)
                button.callback = self.make_direct(direction)
                self.direct_buttons[direction] = button
                self.add_item(button)
        for player in self.players:
            if player.id:
                QM_ACTIVE[player.id] = time.monotonic()

    def make_direct(self, direction: str):
        async def callback(interaction: discord.Interaction):
            await self.submit(interaction, interaction.user.id, direction, self.round_id, private=False)

        return callback

    @property
    def rules(self) -> dict:
        return self.engine.rules

    def make_embed(self, intro: str = "") -> discord.Embed:
        a, b = self.players
        engine = self.engine
        goals = self.rules["goals_to_win"]
        steps = self.rules["steps"]
        text = intro
        text += f"**{a.display_name}** {engine.scores[0]}  -  {engine.scores[1]} **{b.display_name}**\n"
        text += f"Attacks: {engine.attacks[0]}/{self.rules['max_attacks']} - {engine.attacks[1]}/{self.rules['max_attacks']}\n"
        if self.last:
            text += f"\n{self.last}\n"
        attacker = self.players[engine.attacker]
        defender = self.players[engine.defender]
        text += f"\n⚔️ **ATTACKING:** {attacker.display_name}\n🛡️ **DEFENDING:** {defender.display_name}\n"
        text += f"Attack: {qm_bar(engine.step, steps)} (needs {steps} steps in a row)\n"
        if self.vs_bot:
            you_attack = engine.attacker == 0
            for direction, button in self.direct_buttons.items():
                button.label = f"{'Attack' if you_attack else 'Guard'} {QM_LABEL[direction]}"
            text += (
                f"**Your turn to {'⚔️ ATTACK' if you_attack else '🛡️ DEFEND'}!** "
                f"Pick where to {'go' if you_attack else 'guard'} in {QM_PICK_TIME} seconds."
            )
        else:
            text += f"Both of you press **Pick your move**. You have {QM_PICK_TIME} seconds."
        embed = discord.Embed(title=f"Quick match: {a.display_name} vs {b.display_name}", description=text)
        if self.vs_bot:
            embed.color = discord.Color.blue() if engine.attacker == 0 else discord.Color.orange()  # blue: you attack, orange: you defend
        embed.set_footer(text=f"First to {goals} goals, or the higher score after {self.rules['max_attacks']} attacks each")
        return embed

    def start_timer(self):
        self.timer = asyncio.create_task(self.round_timer(self.round_id))

    async def refresh(self):
        if self.message is None:
            return
        try:
            await self.message.edit(embed=self.make_embed(), view=self)
        except discord.HTTPException:
            pass

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id not in [player.id for player in self.players]:
            await interaction.response.send_message("You're not in this match.", ephemeral=True)
            return False
        return await interaction.client.blacklist_check(interaction)

    @discord.ui.button(label="Pick your move", emoji="🎯", style=discord.ButtonStyle.primary)
    async def pick_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        user = interaction.user
        if self.finished or self.resolving:
            await interaction.response.send_message("Hold on, the round is being settled.", ephemeral=True)
            return
        if user.id in self.picks:
            await interaction.response.send_message("You're already locked in for this round.", ephemeral=True)
            return
        index = [player.id for player in self.players].index(user.id)
        role = "⚔️ You're **attacking**. Where do you want to go?" if self.engine.attacker == index else "🛡️ You're **defending**. Where do you guard?"
        await interaction.response.send_message(role, view=QuickMatchPickView(self, user.id, self.round_id), ephemeral=True)

    async def submit(self, interaction: discord.Interaction, user_id: int, pick: str, round_id: int, private: bool):
        if self.finished or round_id != self.round_id or self.resolving:
            if private:
                await interaction.response.edit_message(content="That round is already over.", view=None)
            else:
                await interaction.response.send_message("Hold on, the round is being settled.", ephemeral=True)
            return
        if user_id in self.picks:
            if private:
                await interaction.response.edit_message(content="You're already locked in.", view=None)
            else:
                await interaction.response.send_message("You're already locked in.", ephemeral=True)
            return
        self.picks[user_id] = pick
        self.misses[user_id] = 0
        self.last_interaction = interaction
        if private:
            await interaction.response.edit_message(content=f"Locked in: **{QM_LABEL[pick]}** {QM_EMOJI[pick]}", view=None)
        else:
            await interaction.response.defer()
        if self.vs_bot:
            self.picks[0] = self.bot_choice()
            self.habits["attack" if self.engine.attacker == 0 else "defend"].append(pick)  # the bot learns it only after picking
        if len(self.picks) >= 2 and not self.resolving:
            self.resolving = True
            await self.resolve()

    def bot_choice(self) -> str:
        """The bot's pick for this round, from what the player did in the role they have now (never from their current pick)."""
        human_attacks = self.engine.attacker == 0
        return qm_bot_pick(not human_attacks, self.habits["attack" if human_attacks else "defend"])

    async def round_timer(self, round_id: int):
        await asyncio.sleep(QM_PICK_TIME)
        if self.finished or round_id != self.round_id or self.resolving:
            return
        self.resolving = True
        humans = [player for player in self.players if player.id]
        for player in humans:
            if player.id not in self.picks:
                self.picks[player.id] = random.choice(QM_DIRS)
                self.auto.add(player.id)
                self.misses[player.id] += 1
        if self.vs_bot and 0 not in self.picks:
            self.picks[0] = self.bot_choice()
        gone = [player for player in humans if self.misses[player.id] >= QM_MISS_LIMIT]
        if len(gone) == 2:
            await self.cancel()
        elif len(gone) == 1:
            await self.finish(1 - self.players.index(gone[0]), forfeit=gone[0])
        else:
            await self.resolve()

    async def resolve(self):
        if self.timer is not None and self.timer is not asyncio.current_task():
            self.timer.cancel()
        engine = self.engine
        attacker, defender = self.players[engine.attacker], self.players[engine.defender]
        attack_pick, defend_pick = self.picks[attacker.id], self.picks[defender.id]
        info = engine.play(attack_pick, defend_pick)
        pair = f"{attacker.display_name} went **{QM_LABEL[attack_pick]}** and {defender.display_name} guarded **{QM_LABEL[defend_pick]}**"
        steps = self.rules["steps"]
        if info["outcome"] == "step":
            self.last = f"{pair}: gets past! ✅ ({info['step']}/{steps})"
        elif info["outcome"] == "goal":
            self.last = f"{pair}: through for the third time! ⚽ **GOAL for {attacker.display_name}!**" if steps == 3 else f"{pair}: ⚽ **GOAL for {attacker.display_name}!**"
        else:
            self.last = f"{pair}: 🚫 **Intercepted!** {attacker.display_name}'s attack is over."
        for player in self.players:
            if player.id not in self.auto and player.id:
                self.misses[player.id] = 0
        self.round_id += 1
        self.picks = {}
        self.auto = set()
        self.resolving = False
        if engine.over:
            await self.finish(engine.winner)
            return
        await self.refresh()
        self.start_timer()

    async def cancel(self):
        self.finished = True
        self.stop()
        for player in self.players:
            QM_ACTIVE.pop(player.id, None)
        embed = discord.Embed(title="Quick match cancelled", description="Nobody picked for two rounds in a row.", color=RED)
        if self.message is not None:
            try:
                await self.message.edit(embed=embed, view=None)
            except discord.HTTPException:
                pass

    async def finish(self, winner: int | None, forfeit=None):
        """End the match: pay the rewards, start the cooldowns, count it for quests and the leaderboard."""
        self.finished = True
        self.stop()
        if self.timer is not None and self.timer is not asyncio.current_task():
            self.timer.cancel()
        engine = self.engine
        rules = self.rules
        a, b = self.players
        text = f"**{a.display_name}** {engine.scores[0]}  -  {engine.scores[1]} **{b.display_name}**\n"
        if self.last:
            text += f"\n{self.last}\n"
        if forfeit is not None:
            text += f"\n⏱️ {forfeit.display_name} stopped picking and forfeits the match."
        if winner is None:
            text += "\n🤝 **It's a draw!**"
        else:
            text += f"\n🏆 **{self.players[winner].display_name} wins!**"

        packs = []
        events = []
        for index, person in enumerate(self.players):
            if not person.id:
                continue
            result = "draw" if winner is None else ("win" if winner == index else "loss")
            coins = rules["win_coins"] if result == "win" else rules["draw_coins"] if result == "draw" else 0
            pack_size = rules["win_pack"] if result == "win" else rules["draw_pack"] if result == "draw" else 0
            row = None
            try:
                async with user_lock(person.id):
                    row, _ = await Player.objects.aget_or_create(discord_id=person.id)
                    row.extra_data = with_qm_cooldown(row.extra_data)
                    await row.asave(update_fields=["extra_data"])
                    if coins and settings.currency_name:
                        await row.add_money(coins)
            except Exception:
                log.exception("Could not save a quick match result")
            if coins and settings.currency_name:
                text += f"\n+{coins} {settings.currency_name} for {person.display_name}."
            pack_xp = 0
            if pack_size and row is not None:
                try:
                    lines, featured, data = await grant_pack(row, pack_size)
                    pack_xp = getattr(lines, "xp", 0)
                    if lines:
                        title = "Winner's club pack opened!" if result == "win" else "Draw: your club pack opened!"
                        packs.append((person, pack_embed(title, lines, featured, data, "Quick match prize")))
                except Exception:
                    log.exception("Could not open the quick match pack")
            events.append((person, dict(quickmatch_event(self.mode, result, not self.vs_bot), xp=pack_xp)))
            QM_ACTIVE.pop(person.id, None)

        embed = discord.Embed(
            title="Quick match over", description=text, color=GOLD if winner is None else GREEN
        )
        if self.message is not None:
            try:
                await self.message.edit(embed=embed, view=None)
            except discord.HTTPException:
                pass
            for person, pack in packs:
                try:
                    await self.message.channel.send(content=person.mention, embed=pack[0], file=pack[1])
                except Exception:
                    log.exception("Could not send the quick match pack")
        last = self.last_interaction
        for person, event in events:
            await fire_quest(
                person.id,
                event,
                last if last is not None and last.user.id == person.id else None,
                message_channel(self.message),
            )


class QuickMatchChallenge(discord.ui.View):
    """The friend challenge for /club quickmatch."""

    def __init__(self, challenger, opponent, mode: str = QUICKMATCH_DEFAULT_MODE):
        super().__init__(timeout=QM_REQUEST_TIME)
        self.challenger = challenger
        self.opponent = opponent
        self.mode = mode
        self.message = None
        self.done = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id not in (self.challenger.id, self.opponent.id):
            await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        if self.done or self.message is None:
            return
        try:
            await self.message.edit(content=f"{self.opponent.mention} didn't answer in time, so the challenge expired.", view=None)
        except discord.HTTPException:
            pass

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.opponent.id:
            await interaction.response.send_message(f"Only {self.opponent.display_name} can accept.", ephemeral=True)
            return
        self.done = True
        self.stop()
        await interaction.response.defer()
        error = None
        for person in (self.challenger, self.opponent):
            row, _ = await Player.objects.aget_or_create(discord_id=person.id)
            ready = qm_wait(row.extra_data)
            if ready:
                error = f"{person.mention}: you can play /{CLUB_GROUP} quickmatch again <t:{int(ready.timestamp())}:R>."
                break
            if qm_busy(person.id):
                error = f"{person.mention} is already in a quick match."
                break
        if error is not None:
            await interaction.edit_original_response(content=error, embed=None, view=None)
            return
        match = QuickMatchView([self.challenger, self.opponent], False, self.mode)
        starter = match.players[match.first]
        await interaction.edit_original_response(
            content=None, embed=match.make_embed(f"🪙 Coin toss: **{starter.display_name}** attacks first.\n\n"), view=match
        )
        match.message = interaction.message
        match.start_timer()

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.done = True
        self.stop()
        await interaction.response.edit_message(content=f"{self.opponent.display_name} declined the challenge.", view=None)


def quickmatch_event(mode: str, result: str, friend: bool) -> dict:
    """The quest event for a finished quick match. result is "win", "draw" or "loss"."""
    return {"kind": "quickmatch", "mode": mode, "result": result, "win": result == "win", "friend": friend}


async def quickmatch_command(interaction: discord.Interaction, friend):
    """/club quickmatch: against the bot, or against a friend if one is given."""
    user = interaction.user
    if friend is not None:
        if friend.id == user.id:
            await interaction.response.send_message("You can't challenge yourself! Leave the friend empty to play the bot.", ephemeral=True)
            return
        if friend.bot:
            await interaction.response.send_message("Bots can't play quick match. Leave the friend empty to play the bot.", ephemeral=True)
            return
    people = [user] + ([friend] if friend is not None else [])
    for person in people:
        row, _ = await Player.objects.aget_or_create(discord_id=person.id)
        ready = qm_wait(row.extra_data)
        who = "You" if person.id == user.id else person.display_name
        if ready:
            await interaction.response.send_message(
                f"{who} can play a quick match again <t:{int(ready.timestamp())}:R>.", ephemeral=True
            )
            return
        if qm_busy(person.id):
            await interaction.response.send_message(f"{who} {'are' if person.id == user.id else 'is'} already in a quick match.", ephemeral=True)
            return
    rules = QUICKMATCH_MODES[QUICKMATCH_DEFAULT_MODE]
    prize = f"Win: {rules['win_pack']} club pack + {rules['win_coins']} {settings.currency_name}. Draw: {rules['draw_pack']} club + {rules['draw_coins']} {settings.currency_name}."
    if friend is None:
        match = QuickMatchView([user, QuickMatchBot()], True)
        starter = match.players[match.first]
        intro = (
            f"🪙 Coin toss: **{starter.display_name}** attacks first.\n"
            f"Different picks move an attack on a step, the same pick means the defender intercepts. {rules['steps']} steps in a row scores.\n{prize}\n\n"
        )
        await interaction.response.send_message(embed=match.make_embed(intro), view=match)
        match.message = await interaction.original_response()
        match.start_timer()
        return
    text = (
        f"{friend.mention}, {user.mention} challenges you to a quick match!\n"
        f"Attack and defend with left, centre or right. Different picks move an attack on, the same pick is an interception.\n{prize}"
    )
    view = QuickMatchChallenge(user, friend)
    await interaction.response.send_message(text, view=view, allowed_mentions=discord.AllowedMentions(users=[friend]))
    view.message = await interaction.original_response()


class ClubPackGroup(commands.GroupCog, name=PACK_GROUP):
    """The free packs: /clubpack daily and /clubpack weekly."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="daily")
    async def daily(self, interaction: discord.Interaction):
        """Claim your free daily pack of random clubs."""
        now = timezone.now()
        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            data = dict(player.extra_data or {})
            previous = data.get(DAILY_PACK_KEY)
            last = None
            if previous:
                try:
                    last = datetime.fromisoformat(previous)
                except ValueError:
                    last = None
            if last is not None and now - last < DAILY_PACK_COOLDOWN:
                ready = int((last + DAILY_PACK_COOLDOWN).timestamp())
                await interaction.response.send_message(
                    f"You already claimed your daily pack. Come back <t:{ready}:R>.", ephemeral=True
                )
                return
            data[DAILY_PACK_KEY] = now.isoformat()
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])

        await interaction.response.defer()
        try:
            lines, featured, image = await grant_pack(player, DAILY_PACK_SIZE)
            if not lines:
                raise ValueError("There are no clubs yet.")
        except Exception:
            log.exception("Daily pack failed")
            async with user_lock(interaction.user.id):
                fresh, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
                data = dict(fresh.extra_data or {})
                if previous:
                    data[DAILY_PACK_KEY] = previous
                else:
                    data.pop(DAILY_PACK_KEY, None)
                fresh.extra_data = data
                await fresh.asave(update_fields=["extra_data"])
            await interaction.followup.send("Something went wrong opening your daily pack, so you can try again.")
            return

        embed, file = pack_embed("Daily pack opened!", lines, featured, image, "Come back in 24 hours for another one")
        await interaction.followup.send(embed=embed, file=file)
        await fire_quest(interaction.user.id, {"kind": "daily_pack", "xp": getattr(lines, "xp", 0)}, interaction)

    @app_commands.command(name="weekly")
    async def weekly(self, interaction: discord.Interaction):
        """Claim your free weekly pack: 3 shiny clubs, maybe a prismatic one."""
        now = timezone.now()
        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            data = dict(player.extra_data or {})
            previous = data.get(WEEKLY_PACK_KEY)
            last = None
            if previous:
                try:
                    last = datetime.fromisoformat(previous)
                except ValueError:
                    last = None
            if last is not None and now - last < WEEKLY_PACK_COOLDOWN:
                ready = int((last + WEEKLY_PACK_COOLDOWN).timestamp())
                await interaction.response.send_message(
                    f"You already claimed your weekly pack. Come back <t:{ready}:R>.", ephemeral=True
                )
                return
            data[WEEKLY_PACK_KEY] = now.isoformat()
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])

        await interaction.response.defer()
        try:
            lines, featured, image = await grant_weekly_pack(player)
            if not lines:
                raise ValueError("There are no clubs yet.")
        except Exception:
            log.exception("Weekly pack failed")
            async with user_lock(interaction.user.id):
                fresh, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
                data = dict(fresh.extra_data or {})
                if previous:
                    data[WEEKLY_PACK_KEY] = previous
                else:
                    data.pop(WEEKLY_PACK_KEY, None)
                fresh.extra_data = data
                await fresh.asave(update_fields=["extra_data"])
            await interaction.followup.send("Something went wrong opening your weekly pack, so you can try again.")
            return

        embed, file = pack_embed("Weekly pack opened!", lines, featured, image, "Come back in 7 days for another one")
        await interaction.followup.send(embed=embed, file=file)
        await fire_quest(interaction.user.id, {"kind": "weekly_pack", "xp": getattr(lines, "xp", 0)}, interaction)



class PenaltyGroup(commands.GroupCog, name="penalty"):
    """Penalty shootouts."""

    def __init__(self, bot):
        self.bot = bot

    async def use_try(self, interaction: discord.Interaction, bucket: str):
        """Use one try of /penalty bot, long or endless. Sends the 'no tries left' message and returns None if there is none."""
        label = {"bot": "/penalty bot", "long": "long /penalty bot", "endless": "/penalty endless", "keeper": "/penalty goalkeeper"}[bucket]
        async with user_lock(interaction.user.id):
            player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
            passed = has_pass(player.extra_data)
            left, limit, refill = penalty_tries(player.extra_data, bucket)
            if left <= 0:
                text = f"You've used all **{limit}** of your {label} tries. They refill <t:{int(refill.timestamp())}:R>."
                if not passed:
                    text += f"\n🎟️ The Penalty Pass in /{CLUB_GROUP} shop gives you more tries."
                await interaction.response.send_message(text, ephemeral=True)
                return None
            player.extra_data = with_penalty_try(player.extra_data, bucket)
            await player.asave(update_fields=["extra_data"])
            line = tries_line(player.extra_data, bucket)
        return passed, line

    @app_commands.command(name="bot")
    @app_commands.describe(
        long=f"Play a long shootout: {PENALTY_LONG_KICKS} kicks, score {PENALTY_LONG_WIN_GOALS} to win a pack of {PENALTY_LONG_PACK} clubs"
    )
    async def vs_bot(self, interaction: discord.Interaction, long: bool = False):
        """Take 5 penalties against the bot's keeper. 3 goals wins a club pack, a perfect 5/5 wins a bigger one."""
        got = await self.use_try(interaction, "long" if long else "bot")
        if got is None:
            return
        view = BotPenaltyView(interaction.user, long=long, passed=got[0], tries=got[1])
        await interaction.response.send_message(embed=view.make_embed(), view=view)
        view.message = await interaction.original_response()

    @app_commands.command(name="freeplay")
    async def freeplay(self, interaction: discord.Interaction):
        """Practise penalties against the bot. No cooldown, 1 coin per goal and a lucky chance at a club."""
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        view = FreeplayView(interaction.user, passed=has_pass(player.extra_data))
        await interaction.response.send_message(embed=view.make_embed(), view=view)
        view.message = await interaction.original_response()

    @app_commands.command(name="endless")
    async def endless(self, interaction: discord.Interaction):
        """Score penalties until you miss. Every goal pays coins, 10 in a row wins a pack."""
        got = await self.use_try(interaction, "endless")
        if got is None:
            return
        view = EndlessView(interaction.user, passed=got[0], tries=got[1])
        await interaction.response.send_message(embed=view.make_embed(), view=view)
        view.message = await interaction.original_response()

    @app_commands.command(name="goalkeeper")
    async def goalkeeper(self, interaction: discord.Interaction):
        """Be the keeper: dive to stop 5 shots. 2 saves wins a club pack, saving all 5 is a clean sheet."""
        got = await self.use_try(interaction, "keeper")
        if got is None:
            return
        view = KeeperView(interaction.user, passed=got[0], tries=got[1])
        await interaction.response.send_message(embed=view.make_embed(), view=view)
        view.message = await interaction.original_response()

    @app_commands.command(name="friend")
    @app_commands.describe(
        opponent="Who you want to play",
        bet=(
            f"Coins each of you put in (at least {PENALTY_MIN_BET}). The winner takes both. "
            "Bet more than you have and your whole balance goes in. Leave empty to play for fun"
        ),
    )
    async def friend(
        self,
        interaction: discord.Interaction,
        opponent: discord.User,
        bet: Optional[app_commands.Range[int, PENALTY_MIN_BET, PENALTY_BET_MAX]] = None,
    ):
        """Challenge a friend to a penalty shootout. The winner gets a club pack."""
        user = interaction.user
        if opponent.id == user.id:
            await interaction.response.send_message("You can't challenge yourself!", ephemeral=True)
            return
        if opponent.bot:
            await interaction.response.send_message("Bots can't take penalties. Try /penalty bot!", ephemeral=True)
            return

        me, _ = await Player.objects.aget_or_create(discord_id=user.id)
        them, _ = await Player.objects.aget_or_create(discord_id=opponent.id)
        for person, row in ((user, me), (opponent, them)):
            ready = penalty_wait(row.extra_data, "friend")
            if ready:
                await interaction.response.send_message(f"{person.display_name}: {cooldown_text(ready, 'friend')}", ephemeral=True)
                return
        all_in = False
        if bet:
            if not settings.currency_name:
                await interaction.response.send_message("Currency is not enabled, so there's no betting.", ephemeral=True)
                return
            if me.money < PENALTY_MIN_BET:
                await interaction.response.send_message(
                    f"You need at least {PENALTY_MIN_BET} {settings.currency_name} to bet. "
                    "You can still play without a bet.",
                    ephemeral=True,
                )
                return
            all_in = bet > me.money
            if all_in:
                bet = me.money  # bet more than you have and your whole balance goes in
            if them.money < bet:
                await interaction.response.send_message(
                    f"{opponent.display_name} only has {them.money} {settings.currency_name}, "
                    f"so they can't match a {bet} bet. Try a smaller bet (at least {PENALTY_MIN_BET}) or play without one.",
                    ephemeral=True,
                )
                return

        text = f"{opponent.mention}, {user.mention} challenges you to a penalty shootout!"
        if bet:
            text += f"\n💰 Bet: **{bet} {settings.currency_name}** each. The winner takes **{2 * bet}**."
            if all_in:
                text += f"\n{user.display_name} went all in with their whole balance."
        text += f"\nThe winner also gets a free pack of {PENALTY_FRIEND_PACK} clubs."
        view = ChallengeView(user, opponent, bet or 0)
        await interaction.response.send_message(
            text, view=view, allowed_mentions=discord.AllowedMentions(users=[opponent])
        )
        view.message = await interaction.original_response()

    @app_commands.command(name="leaderboards")
    async def leaderboard(self, interaction: discord.Interaction):
        """See the best penalty players: endless streaks, win rate and goalkeeper saves."""
        await interaction.response.defer()
        entries = await load_penalty_board()
        view = PenaltyBoardView(interaction.user.id, entries)
        view.message = await interaction.followup.send(
            embed=view.make_embed(), view=view, wait=True, allowed_mentions=discord.AllowedMentions.none()
        )


class ClubGame(commands.GroupCog, name=GUESS_GROUP):
    """Guess the club from its picture."""

    def __init__(self, bot):
        self.bot = bot
        self.cooldowns: dict[int, float] = {}
        self.hard_cooldowns: dict[int, float] = {}
        self.blur_cooldowns: dict[int, float] = {}
        self.palette_cooldowns: dict[int, float] = {}
        self.silhouette_cooldowns: dict[int, float] = {}
        self.zoom_cooldowns: dict[int, float] = {}
        self.scramble_cooldowns: dict[int, float] = {}
        self.rounds: dict = {}

    async def can_start(self, interaction: discord.Interaction, cooldowns: dict) -> float | None:
        """Checks that no round is running in this channel and the player's cooldown is over. Returns the time on the clock, or None (already answered)."""
        current = self.rounds.get(interaction.channel_id)
        if current is not None and not current.finished:
            await interaction.response.send_message("There's already a round running in this channel!", ephemeral=True)
            return None
        now = time.monotonic()
        wait = cooldowns.get(interaction.user.id, 0) - now
        if wait > 0:
            await interaction.response.send_message(f"Slow down! Try again in {int(wait) + 1} seconds.", ephemeral=True)
            return None
        return now

    async def one_club(self, interaction: discord.Interaction):
        picks = await pick_clubs(1, secret=True)
        if not picks:
            await interaction.response.send_message("There are no clubs yet.", ephemeral=True)
            return None
        await interaction.response.defer()
        return picks[0]

    @app_commands.command(name=GUESS_COMMAND, description="Guess the club from its logo. Twin and triple rounds can show up.")
    async def guess_the_club(self, interaction: discord.Interaction):
        now = await self.can_start(interaction, self.cooldowns)
        if now is None:
            return
        roll = random.random()
        picks = await pick_clubs(3 if roll < TRIPLE_CHANCE else 2 if roll < TRIPLE_CHANCE + TWIN_CHANCE else 1, secret=True)
        if not picks:
            await interaction.response.send_message("There are no clubs yet.", ephemeral=True)
            return

        await interaction.response.defer()
        if len(picks) >= 2:
            await self.start_twin(interaction, picks, now)
        else:
            await self.start_single(interaction, picks[0][0], picks[0][1], now)

    @app_commands.command(name=HARD_COMMAND, description="You only see 1 square of the logo. Nicknames count.")
    async def guess_the_club_hard(self, interaction: discord.Interaction):
        now = await self.can_start(interaction, self.hard_cooldowns)
        if now is None:
            return
        pick = await self.one_club(interaction)
        if pick is None:
            return
        await self.start_piece(interaction, pick[0], pick[1], now)

    @app_commands.command(name=BLUR_COMMAND, description="The logo starts blurry and sharpens every 4 seconds. Faster answers pay more.")
    async def guess_the_club_blur(self, interaction: discord.Interaction):
        now = await self.can_start(interaction, self.blur_cooldowns)
        if now is None:
            return
        pick = await self.one_club(interaction)
        if pick is None:
            return
        await self.start_blur(interaction, pick[0], pick[1], now)

    @app_commands.command(name=PALETTE_COMMAND, description="Guess the club from the main colours of its logo, shown as a pie chart.")
    async def guess_the_club_palette(self, interaction: discord.Interaction):
        now = await self.can_start(interaction, self.palette_cooldowns)
        if now is None:
            return
        pick = await self.one_club(interaction)
        if pick is None:
            return
        await self.start_palette(interaction, pick[0], now)  # the version rolled for the spawn is ignored: palette rounds are always normal

    @app_commands.command(name=SILHOUETTE_COMMAND, description="Guess the club from the black outline of its logo.")
    async def guess_the_club_silhouette(self, interaction: discord.Interaction):
        now = await self.can_start(interaction, self.silhouette_cooldowns)
        if now is None:
            return
        pick = await self.one_club(interaction)
        if pick is None:
            return
        await self.start_silhouette(interaction, pick[0], now)

    @app_commands.command(name=ZOOM_COMMAND, description="Starts as an extreme close-up of the logo and zooms out every 12 seconds.")
    async def guess_the_club_zoom(self, interaction: discord.Interaction):
        now = await self.can_start(interaction, self.zoom_cooldowns)
        if now is None:
            return
        pick = await self.one_club(interaction)
        if pick is None:
            return
        await self.start_zoom(interaction, pick[0], now)

    @app_commands.command(name="marathon", description="10 clubs in a row (30 seconds each). The last one is a shiny or better. One miss ends it.")
    async def guess_marathon(self, interaction: discord.Interaction):
        await load_sibling("marathon").start(interaction)

    @app_commands.command(name=SCRAMBLE_COMMAND, description="The logo is cut into 16 tiles and shuffled. Which club is it?")
    async def guess_the_club_scramble(self, interaction: discord.Interaction):
        now = await self.can_start(interaction, self.scramble_cooldowns)
        if now is None:
            return
        pick = await self.one_club(interaction)
        if pick is None:
            return
        await self.start_scramble(interaction, pick[0], now)

    def round_embed(self, title: str, text: str, club: Club, reward_amount: int, seconds: int, extra: str = "", tier: str = "normal") -> discord.Embed:
        reward = f" The first correct answer wins {reward_amount} {settings.currency_name}." if settings.currency_name else ""
        lines = ""
        if tier != "normal":
            lines += f"{TIER_EMOJI[tier]} **{TIER_NAME[tier]} club!**\n"
        if club.featured:
            lines += "🔥 **Featured club!**\n"
        if club.is_secret:
            lines += "🟣 **Secret club!**\n"
        embed = discord.Embed(title=title, description=f"{lines}{text} You have {seconds} seconds.{reward}\n{extra or 'One wrong guess and you are out for this round.'}")
        if tier != "normal":
            embed.color = TIER_COLOR[tier]
        elif club.is_secret:
            embed.color = SECRET_COLOR
        embed.set_image(url="attachment://club.png")
        return embed

    async def send_reveal_round(self, interaction: discord.Interaction, view: RevealQuizView, embed: discord.Embed, image: bytes):
        message = await interaction.followup.send(embed=embed, file=discord.File(io.BytesIO(image), filename="club.png"), view=view, wait=True)
        view.message = message
        self.rounds[interaction.channel_id] = view

    async def start_palette(self, interaction: discord.Interaction, club: Club, now: float):
        try:
            data = await asyncio.to_thread(read_image, club)
            pie = await asyncio.to_thread(build_palette_image, data)
            reveal = await asyncio.to_thread(build_spawn_image, data, moon_kind(club, "normal"), "normal")
        except Exception:
            log.exception("Could not build the palette round for club %s", club.name)
            await interaction.followup.send("Couldn't load this club's image, try again.")
            return

        self.palette_cooldowns[interaction.user.id] = now + PALETTE_COOLDOWN
        reward_amount = palette_reward(club)
        reward = f" The first correct answer wins {reward_amount} {settings.currency_name}." if settings.currency_name else ""
        embed = discord.Embed(
            title="Guess the club! (PALETTE)",
            description=(
                f"These are the main colours of a club's logo. Which club is it? You have {PALETTE_TIME} seconds.{reward}\n"
                "One wrong guess and you're out for this round."
            ),
        )
        embed.set_image(url="attachment://club.png")
        view = PaletteQuizView(club, accepted_answers(club), embed, interaction.user.id, reward_amount, reveal)
        await self.send_reveal_round(interaction, view, embed, pie)

    async def start_piece(self, interaction: discord.Interaction, club: Club, tier: str, now: float):
        try:
            data = await asyncio.to_thread(read_image, club)
            piece = await asyncio.to_thread(build_piece_image, data)
            reveal = await asyncio.to_thread(build_spawn_image, data, moon_kind(club, tier), tier)
        except Exception:
            log.exception("Could not build the piece round for club %s", club.name)
            await interaction.followup.send("Couldn't load this club's image, try again.")
            return

        self.hard_cooldowns[interaction.user.id] = now + HARD_COOLDOWN
        reward_amount = hard_reward(club, tier)
        embed = self.round_embed("Guess the club! (PIECE)", "This is 1 square out of 16 of a club's logo. Which club is it?", club, reward_amount, HARD_TIME, "No hints! One wrong guess and you are out for this round.", tier)
        view = RevealQuizView(club, tier, accepted_answers(club), embed, interaction.user.id, reward_amount, reveal, "piece", HARD_TIME, hint=False)
        await self.send_reveal_round(interaction, view, embed, piece)

    async def start_silhouette(self, interaction: discord.Interaction, club: Club, now: float):
        try:
            # a plain shape (a bare shield or circle) makes a boring round, so look for a club with a more distinctive outline
            data = await asyncio.to_thread(read_image, club)
            best = (await asyncio.to_thread(logo_solidity, data), club, data)
            tries = 0
            while best[0] > SILHOUETTE_MAX_SOLIDITY and tries < 8:
                tries += 1
                picks = await pick_clubs(1, secret=True)
                if not picks:
                    break
                other = picks[0][0]
                other_data = await asyncio.to_thread(read_image, other)
                score = await asyncio.to_thread(logo_solidity, other_data)
                if score < best[0]:
                    best = (score, other, other_data)
            _, club, data = best
            shape = await asyncio.to_thread(build_silhouette_image, data)
            reveal = await asyncio.to_thread(build_spawn_image, data, moon_kind(club, "normal"), "normal")
        except Exception:
            log.exception("Could not build the silhouette round for club %s", club.name)
            await interaction.followup.send("Couldn't load this club's image, try again.")
            return

        self.silhouette_cooldowns[interaction.user.id] = now + SILHOUETTE_COOLDOWN
        reward_amount = club_bonus_reward(club, SILHOUETTE_BASE_REWARD)
        embed = self.round_embed("Guess the club! (SILHOUETTE)", "This is the outline of a club's logo. Which club is it?", club, reward_amount, SILHOUETTE_TIME)
        view = RevealQuizView(club, "normal", accepted_answers(club), embed, interaction.user.id, reward_amount, reveal, "silhouette", SILHOUETTE_TIME)
        await self.send_reveal_round(interaction, view, embed, shape)

    async def start_zoom(self, interaction: discord.Interaction, club: Club, now: float):
        try:
            data = await asyncio.to_thread(read_image, club)
            frames = await asyncio.to_thread(build_zoom_frames, data)
            reveal = await asyncio.to_thread(build_spawn_image, data, moon_kind(club, "normal"), "normal")
        except Exception:
            log.exception("Could not build the zoom round for club %s", club.name)
            await interaction.followup.send("Couldn't load this club's image, try again.")
            return

        self.zoom_cooldowns[interaction.user.id] = now + ZOOM_COOLDOWN
        reward_amount = club_bonus_reward(club, ZOOM_BASE_REWARD)
        embed = self.round_embed("Guess the club! (ZOOM)", f"This is a close-up of a club's logo. It zooms out every {ZOOM_STEP_SECONDS} seconds. Which club is it?", club, reward_amount, ZOOM_TIME)
        view = ZoomQuizView(club, accepted_answers(club), embed, interaction.user.id, reward_amount, reveal, frames)
        await self.send_reveal_round(interaction, view, embed, frames[0])
        view.started = time.monotonic()
        view.start_animation()

    async def start_scramble(self, interaction: discord.Interaction, club: Club, now: float):
        try:
            data = await asyncio.to_thread(read_image, club)
            board = await asyncio.to_thread(build_scramble_image, data)
            reveal = await asyncio.to_thread(build_spawn_image, data, moon_kind(club, "normal"), "normal")
        except Exception:
            log.exception("Could not build the scramble round for club %s", club.name)
            await interaction.followup.send("Couldn't load this club's image, try again.")
            return

        self.scramble_cooldowns[interaction.user.id] = now + SCRAMBLE_COOLDOWN
        reward_amount = club_bonus_reward(club, SCRAMBLE_BASE_REWARD)
        embed = self.round_embed("Guess the club! (SCRAMBLE)", "The tiles of a club's logo have been shuffled. Which club is it?", club, reward_amount, SCRAMBLE_TIME)
        view = RevealQuizView(club, "normal", accepted_answers(club), embed, interaction.user.id, reward_amount, reveal, "scramble", SCRAMBLE_TIME)
        await self.send_reveal_round(interaction, view, embed, board)

    async def start_blur(self, interaction: discord.Interaction, club: Club, tier: str, now: float):
        try:
            data = await asyncio.to_thread(read_image, club)
            image = await asyncio.to_thread(build_spawn_image, data, moon_kind(club, tier), tier, BLUR_MAX_RADIUS)
        except Exception:
            log.exception("Could not load the image for club %s", club.name)
            await interaction.followup.send("Couldn't load this club's image, try again.")
            return

        self.blur_cooldowns[interaction.user.id] = now + BLUR_COOLDOWN
        intro = ""
        if tier != "normal":
            intro += f"{TIER_EMOJI[tier]} **{TIER_NAME[tier]} club!**\n"
        if club.featured:
            intro += "🔥 **Featured club!**\n"
        if club.is_secret:
            intro += "🟣 **Secret club!**\n"
        embed = discord.Embed(title="Guess the club! (BLUR)")
        if tier != "normal":
            embed.color = TIER_COLOR[tier]
        elif club.is_secret:
            embed.color = SECRET_COLOR
        embed.set_image(url="attachment://club.png")
        view = BlurQuizView(club, tier, accepted_answers(club), embed, interaction.user.id, data, intro)
        embed.description = view.round_text(100)
        message = await interaction.followup.send(
            embed=embed, file=discord.File(io.BytesIO(image), filename="club.png"), view=view, wait=True
        )
        view.message = message
        view.started = time.monotonic()
        self.rounds[interaction.channel_id] = view
        view.start_animation()

    async def start_single(self, interaction: discord.Interaction, club: Club, tier: str, now: float):
        try:
            data = await asyncio.to_thread(read_image, club)
            image = await asyncio.to_thread(build_spawn_image, data, moon_kind(club, tier), tier, 0)
        except Exception:
            log.exception("Could not load the image for club %s", club.name)
            await interaction.followup.send("Couldn't load this club's image, try again.")
            return

        self.cooldowns[interaction.user.id] = now + GUESS_COOLDOWN
        reward_amount = club_reward(club, tier)
        embed = self.round_embed("Guess the club!", "Which club is this?", club, reward_amount, GUESS_TIME, "", tier)
        view = QuizView(club, tier, accepted_answers(club), embed, interaction.user.id, reward_amount, timeout=GUESS_TIME)
        message = await interaction.followup.send(
            embed=embed,
            file=discord.File(io.BytesIO(image), filename="club.png"),
            view=view,
            wait=True,
        )
        view.message = message
        self.rounds[interaction.channel_id] = view

    async def start_twin(self, interaction: discord.Interaction, picks, now: float):
        clubs = [club for club, _ in picks]
        tiers = [tier for _, tier in picks]
        count = len(clubs)
        sides = side_names(count)
        try:
            datas = [await asyncio.to_thread(read_image, club) for club in clubs]
            items = [(datas[i], moon_kind(clubs[i], tiers[i]), tiers[i]) for i in range(count)]
            image = await asyncio.to_thread(build_twin_image, items)
        except Exception:
            log.exception("Could not build the twin image")
            await interaction.followup.send("Couldn't load the club images, try again.")
            return

        self.cooldowns[interaction.user.id] = now + GUESS_COOLDOWN

        reward_text = ""
        if settings.currency_name:
            parts = [f"{sides[i]} pays {club_reward(clubs[i], tiers[i])}" for i in range(count)]
            reward_text = f" {', '.join(parts[:-1])} and {parts[-1]} {settings.currency_name}."
        seconds = TWIN_TIME if count == 2 else TRIPLE_TIME
        intro = (
            f"{'Two' if count == 2 else 'Three'} clubs appeared! You have {seconds} seconds.{reward_text}\n"
            "Each club has its own buttons. A wrong guess only locks you out of that club."
        )
        embed = discord.Embed(title="Twin round! Guess the clubs" if count == 2 else "Triple round! Guess the clubs")
        order = ["normal", "shiny", "prismatic", "cosmic", "darkvoid", "eclipse", "supernova"]
        top = max(tiers, key=order.index)
        if top != "normal":
            embed.color = TIER_COLOR[top]
        elif any(club.is_secret for club in clubs):
            embed.color = SECRET_COLOR
        embed.set_image(url="attachment://twin.png")

        view = TwinQuizView(
            clubs, tiers, [accepted_answers(club) for club in clubs], embed, interaction.user.id, intro, seconds
        )
        embed.description = view.render()
        message = await interaction.followup.send(
            embed=embed,
            file=discord.File(io.BytesIO(image), filename="twin.png"),
            view=view,
            wait=True,
        )
        view.message = message
        self.rounds[interaction.channel_id] = view


# ===================================================================== Auctions (/auction)
AUCTION_GROUP = "auction"
AUCTION_MIN_PRICE = 100  # lowest starting bid (and lowest target)
AUCTION_MAX_BID = 100000  # no bid can go higher; a bid this high wins at once
AUCTION_LIST_COST = 100  # coins it costs to put a club up (not refunded)
AUCTION_MAX_ACTIVE = 3  # running auctions one player may have
AUCTION_MAX_DAYS = 30  # a player auction ends by itself after this (the seller can end it sooner)
AUCTION_RAISE_PERCENT = 5  # a new bid must beat the last one by this much...
AUCTION_MIN_RAISE = 10  # ...and by at least this many coins
BOT_AUCTION_DAYS = 7  # every bot auction runs this long
BOT_AUCTION_START = 100
# The bot's auctions: (weekday, 0 = Monday ... 6 = Sunday, version of the club, chance). A new one starts on its day (UK time), a random club,
# and ends at midnight a week later, when the next one starts. The eclipse is rolled once on its day (the same roll all day).
BOT_AUCTION_SCHEDULE = (
    (0, "cosmic", 1.0),
    (3, "prismatic", 1.0),
    (3, "eclipse", 0.25),
)
BOT_AUCTION_WEEKDAY = {0: "Monday", 1: "Tuesday", 2: "Wednesday", 3: "Thursday", 4: "Friday", 5: "Saturday", 6: "Sunday"}
AUCTION_CHECK_SECONDS = 60  # how often finished auctions are settled and the weekly auction is started
AUCTION_PER_PAGE = 5  # auctions per page of /auction market
AUCTION_LOCK = asyncio.Lock()  # one auction change at a time (bids, endings), so coins and clubs never get mixed up
AUCTION_TIERS = ("normal", "shiny", "prismatic", "cosmic", "eclipse", "supernova")
KEPT_FRAMES_KEY = "kept_frames"  # inside the player's progress numbers: frames earned by owning clubs, kept forever


def money_name() -> str:
    return settings.currency_name or "coins"


def normal_copies(row) -> int:
    return row.count - row.shiny_count - row.prismatic_count - row.cosmic_count - row.eclipse_count - row.supernova_count - row.darkvoid_count


def copies_of(row, tier: str) -> int:
    return normal_copies(row) if tier == "normal" else int(getattr(row, TIER_FIELD[tier], 0) or 0)


def tier_label(tier: str) -> str:
    return "Normal" if tier == "normal" else TIER_NAME[tier]


def auction_label(club, tier: str) -> str:
    """For example: (⭐) **Juventus** 💎 Shiny"""
    marks = f"{LEGACY_MARK} " if club.is_legacy else ""
    extra = f" {TIER_EMOJI[tier]} {TIER_NAME[tier]}" if tier != "normal" else ""
    return f"{marks}**{club.name}**{extra}"


def auction_next_min(a) -> int:
    """The lowest bid that is allowed right now."""
    if not a.bid_count:
        return a.start_price
    return min(AUCTION_MAX_BID, a.bid + max(AUCTION_MIN_RAISE, math.ceil(a.bid * AUCTION_RAISE_PERCENT / 100)))


async def load_auction_settings():
    row = await AuctionSettings.objects.afirst()
    if row is None:
        row = await AuctionSettings.objects.acreate()
    return row


async def load_auction(auction_id: int):
    return await Auction.objects.select_related("club", "seller", "bidder").filter(id=auction_id).afirst()


async def pay_coins(discord_id: int, amount: int):
    if amount <= 0 or not settings.currency_name:
        return
    async with user_lock(discord_id):
        player, _ = await Player.objects.aget_or_create(discord_id=discord_id)
        await player.add_money(amount)


async def charge_coins(discord_id: int, amount: int) -> bool:
    """Take coins from a player. False (and nothing taken) if they don't have enough."""
    if amount <= 0:
        return True
    async with user_lock(discord_id):
        player, _ = await Player.objects.aget_or_create(discord_id=discord_id)
        try:
            await player.remove_money(amount)
        except ValueError:
            return False
    return True


async def take_copy(player: Player, club_id: int, tier: str) -> bool:
    """Remove one copy of this version of a club from a player's collection. False if they don't have one.

    When it was their last copy the whole entry goes, so the club is no longer "found" by them.
    """
    rows = ClubOwnership.objects.filter(player=player, club_id=club_id)
    if tier == "normal":
        changed = await rows.filter(
            count__gt=F("shiny_count") + F("prismatic_count") + F("cosmic_count") + F("eclipse_count") + F("supernova_count") + F("darkvoid_count")
        ).aupdate(count=F("count") - 1)
    else:
        field = TIER_FIELD[tier]
        changed = await rows.filter(**{f"{field}__gte": 1, "count__gte": 1}).aupdate(
            count=F("count") - 1, **{field: F(field) - 1}
        )
    if not changed:
        return False
    await rows.filter(count__lte=0).adelete()
    return True


async def keep_unlocked_frames(player: Player):
    """Frames you earn by owning clubs are yours forever: remember them before a club leaves the collection."""
    extra = dict(player.extra_data or {})
    raw = extra.get(QSTATS_KEY)
    stats = dict(raw) if isinstance(raw, dict) else {}
    kept = set(stats.get(KEPT_FRAMES_KEY) or [])
    changed = False
    for key in sorted(OWNERSHIP_FRAMES):
        if key in kept:
            continue
        try:
            if await frame_lock_reason(player, key) is None:
                kept.add(key)
                changed = True
        except Exception:
            log.exception("Could not check frame %s", key)
    if changed:
        stats[KEPT_FRAMES_KEY] = sorted(kept)
        extra[QSTATS_KEY] = stats
        player.extra_data = extra
        await player.asave(update_fields=["extra_data"])


async def drop_favourite(discord_id: int, club_id: int):
    async with user_lock(discord_id):
        player, _ = await Player.objects.aget_or_create(discord_id=discord_id)
        data = dict(player.extra_data or {})
        raw = data.get(FAVOURITES_KEY)
        if isinstance(raw, list) and club_id in raw:
            data[FAVOURITES_KEY] = [None if value == club_id else value for value in raw]
            player.extra_data = data
            await player.asave(update_fields=["extra_data"])


async def active_auctions_of(player: Player) -> int:
    return await Auction.objects.filter(seller=player, status=Auction.ACTIVE).acount()


async def listed_copies(player: Player, club_id: int | None = None) -> dict:
    """{(club id, version): copies} the player has up in running auctions. Those copies are still in the collection (they leave when the
    auction sells), so they can't be used for anything else meanwhile. Old auctions already took their copy, so they don't count."""
    query = Auction.objects.filter(seller=player, status=Auction.ACTIVE, copy_taken=False)
    if club_id is not None:
        query = query.filter(club_id=club_id)
    listed: dict = {}
    async for cid, tier in query.values_list("club_id", "tier"):
        listed[(cid, tier)] = listed.get((cid, tier), 0) + 1
    return listed


def listed_note(listed_here: int) -> str:
    return f" ({listed_here} of them {'is' if listed_here == 1 else 'are'} in running auctions)" if listed_here else ""


async def check_listing(user_id: int, club_id: int, tier: str):
    """Can this player list this copy right now? Returns (error text or None, club, ownership row)."""
    if not settings.currency_name:
        return "Currency is not enabled, so there are no auctions.", None, None
    config = await load_auction_settings()
    if not config.channel_id:
        return "Auctions aren't set up yet. An admin needs to pick the auction channel with /auction channel first.", None, None
    if tier not in AUCTION_TIERS:
        return "Please pick a club from the list that appears as you type.", None, None
    player, _ = await Player.objects.aget_or_create(discord_id=user_id)
    row = await ClubOwnership.objects.filter(player=player, club_id=club_id, club__enabled=True).select_related("club").afirst()
    if row is None or copies_of(row, tier) < 1:
        return "You don't have that copy of the club (any more).", None, None
    listed = await listed_copies(player, club_id)
    listed_here = sum(listed.values())
    if row.count - listed_here < 2:
        return (
            f"You need **2 copies** of {row.club.name} to sell one. All versions count together, and a copy that is already in an auction doesn't. "
            f"You have {row.count} in total{listed_note(listed_here)}."
        ), None, None
    if copies_of(row, tier) - listed.get((club_id, tier), 0) < 1:
        return "Every copy you have of that version is already in an auction.", None, None
    if await active_auctions_of(player) >= AUCTION_MAX_ACTIVE:
        return f"You already have {AUCTION_MAX_ACTIVE} auctions running. End one first.", None, None
    if player.money < AUCTION_LIST_COST:
        return f"Listing costs {AUCTION_LIST_COST} {money_name()} and you have {player.money}.", None, None
    return None, row.club, row


async def create_listing(user_id: int, club_id: int, tier: str, start: int, target: int):
    """List one copy. Returns (error text or None, auction). The 100 coins are taken here. The copy stays in the seller's collection until it sells."""
    async with AUCTION_LOCK:
        error, club, _row = await check_listing(user_id, club_id, tier)
        if error:
            return error, None
        if not AUCTION_MIN_PRICE <= start <= AUCTION_MAX_BID or not start <= target <= AUCTION_MAX_BID:
            return f"The starting bid must be {AUCTION_MIN_PRICE}-{AUCTION_MAX_BID:,} and the target at least the starting bid.", None
        if not await charge_coins(user_id, AUCTION_LIST_COST):
            return f"Listing costs {AUCTION_LIST_COST} {money_name()}.", None
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        auction = await Auction.objects.acreate(
            seller=player,
            club=club,
            tier=tier,
            start_price=start,
            target_price=target,
            copy_taken=False,
            ends_at=timezone.now() + timedelta(days=AUCTION_MAX_DAYS),
        )
    return None, await load_auction(auction.id)


async def abort_listing(auction_id: int):
    """The listing message couldn't be posted: give the listing fee back (and the club, for an old auction that had taken it)."""
    async with AUCTION_LOCK:
        auction = await load_auction(auction_id)
        if auction is None or auction.status != Auction.ACTIVE:
            return
        auction.status = Auction.CANCELLED
        auction.finished_at = timezone.now()
        await auction.asave(update_fields=["status", "finished_at"])
        if auction.seller_id:
            if auction.copy_taken:
                seller, _ = await Player.objects.aget_or_create(discord_id=auction.seller.discord_id)
                await record_find(seller, auction.club, auction.tier, track=False)
            await pay_coins(auction.seller.discord_id, AUCTION_LIST_COST)


async def take_listed_copy(seller_id: int, club, tier: str) -> bool:
    """A sold copy leaves the seller's collection. False if they don't have it any more."""
    async with user_lock(seller_id):
        seller, _ = await Player.objects.aget_or_create(discord_id=seller_id)
        row = await ClubOwnership.objects.filter(player=seller, club_id=club.id).afirst()
        if row is None or copies_of(row, tier) < 1:
            return False
        try:
            await keep_unlocked_frames(seller)  # before the copy leaves: earned frames stay yours
        except Exception:
            log.exception("Could not keep the unlocked frames")
        taken = await take_copy(seller, club.id, tier)
    if taken and not await ClubOwnership.objects.filter(player=seller, club_id=club.id).aexists():
        await drop_favourite(seller_id, club.id)  # it was their last copy, so it can't stay a favourite
    return taken


async def settle_locked(auction, how: str) -> dict:
    """Finish a running auction. The caller holds AUCTION_LOCK. how: "expired", "accepted" or "cancelled"."""
    club = auction.club
    seller_id = auction.seller.discord_id if auction.seller_id else None
    refunded = None
    if how == "cancelled" and auction.bid_count > 0 and auction.bidder_id:
        refunded = (auction.bidder.discord_id, auction.bid)  # the seller pulled it after a bid: the bidder gets the coins back
        await pay_coins(refunded[0], refunded[1])
    copy_gone = False
    if how != "cancelled" and auction.bid_count > 0 and auction.bidder_id and seller_id and not auction.copy_taken:
        copy_gone = not await take_listed_copy(seller_id, club, auction.tier)  # the copy leaves the seller's collection now
    if copy_gone:  # the seller no longer has it: nobody gets anything, the bidder's coins go back
        refunded = (auction.bidder.discord_id, auction.bid)
        await pay_coins(refunded[0], refunded[1])
        auction.status = Auction.CANCELLED
        result = {"kind": "cancelled", "seller": seller_id, "price": 0, "how": how, "refunded": refunded, "reason": "copy_gone"}
    elif how != "cancelled" and auction.bid_count > 0 and auction.bidder_id:
        winner_id = auction.bidder.discord_id
        winner, _ = await Player.objects.aget_or_create(discord_id=winner_id)
        await record_find(winner, club, auction.tier, source="auction")
        if seller_id:
            await pay_coins(seller_id, auction.bid)  # the bidder's coins were already taken when they bid
        auction.status = Auction.SOLD
        result = {"kind": "sold", "winner": winner_id, "seller": seller_id, "price": auction.bid, "how": how}
    else:
        if seller_id and auction.copy_taken:  # an old auction took the copy when it was listed: give it back
            seller, _ = await Player.objects.aget_or_create(discord_id=seller_id)
            await record_find(seller, club, auction.tier, track=False)
        auction.status = Auction.CANCELLED if how == "cancelled" else Auction.ENDED
        result = {"kind": "cancelled" if how == "cancelled" else "ended", "seller": seller_id, "price": 0, "how": how, "refunded": refunded}
    auction.finished_at = timezone.now()
    await auction.asave(update_fields=["status", "finished_at"])
    return result


async def place_bid(user_id: int, auction_id: int, amount: int):
    """Place a bid. Returns (error text or None, info dict). The coins are taken now and refunded if someone outbids you."""
    async with AUCTION_LOCK:
        auction = await load_auction(auction_id)
        if auction is None or auction.status != Auction.ACTIVE:
            return "This auction is over.", None
        if auction.seller_id and auction.seller.discord_id == user_id:
            return "You can't bid on your own auction.", None
        if auction.bidder_id and auction.bidder.discord_id == user_id:
            return "You're already the highest bidder.", None
        if amount > AUCTION_MAX_BID:
            return f"Bids can't go above {AUCTION_MAX_BID:,} {money_name()}.", None
        lowest = auction_next_min(auction)
        if amount < lowest:
            return f"Your bid has to be at least **{lowest:,}** {money_name()}.", None
        if not settings.currency_name:
            return "Currency is not enabled.", None
        if not await charge_coins(user_id, amount):
            return f"You need **{amount:,}** {money_name()} to bid that (it's held until you're outbid or the auction ends).", None
        previous_id = auction.bidder.discord_id if auction.bidder_id else None
        previous_bid = auction.bid
        bidder, _ = await Player.objects.aget_or_create(discord_id=user_id)
        auction.bidder = bidder
        auction.bid = amount
        auction.bid_count += 1
        await auction.asave(update_fields=["bidder", "bid", "bid_count"])
        if previous_id is not None:
            await pay_coins(previous_id, previous_bid)
        result = None
        if amount >= AUCTION_MAX_BID:
            auction = await load_auction(auction_id)
            result = await settle_locked(auction, "accepted")
    info = {"auction_id": auction_id, "amount": amount, "outbid": previous_id, "outbid_amount": previous_bid, "result": result}
    return None, info


async def withdraw_bid(user_id: int, auction_id: int):
    """Take back your bid on the weekly bot auction. The auction goes back to "no bids" at its starting price.
    Returns (error text or None, info dict)."""
    async with AUCTION_LOCK:
        auction = await load_auction(auction_id)
        if auction is None or auction.status != Auction.ACTIVE:
            return "This auction is over.", None
        if not auction.is_bot:
            return "You can only take a bid back on the weekly bot auction.", None
        if not auction.bidder_id or auction.bidder.discord_id != user_id:
            return "You aren't the highest bidder on it, so there's no bid of yours to take back.", None
        amount = auction.bid
        await pay_coins(user_id, amount)
        auction.bid = 0
        auction.bidder = None
        auction.bid_count = 0
        await auction.asave(update_fields=["bid", "bidder", "bid_count"])
    return None, {"auction_id": auction_id, "amount": amount, "user_id": user_id}


async def announce_withdrawal(bot, info: dict):
    auction = await load_auction(info["auction_id"])
    if auction is None:
        return
    await announce(
        bot,
        f"↩️ <@{info['user_id']}> took back their bid of **{info['amount']:,}** {money_name()} on this week's bot auction "
        f"({auction_label(auction.club, auction.tier)}). It's back to **{auction.start_price:,}**, so bid again!",
        [],
    )
    await refresh_listing(bot, auction.id)


async def end_auction(auction_id: int, how: str, by_user_id: int | None = None):
    """End an auction. Returns (error text or None, result dict). by_user_id is the seller for "accepted" and "cancelled"."""
    async with AUCTION_LOCK:
        auction = await load_auction(auction_id)
        if auction is None or auction.status != Auction.ACTIVE:
            return "This auction is already over.", None
        if how in ("accepted", "cancelled"):
            if not auction.seller_id or auction.seller.discord_id != by_user_id:
                return "That isn't your auction.", None
            if how == "accepted" and auction.bid_count < 1:
                return "Nobody has bid yet, so there's nothing to accept. You can cancel it instead.", None
        result = await settle_locked(auction, how)
    return None, result


# ---- the pictures and messages of an auction
def auction_embed(a) -> discord.Embed:
    club = a.club
    marks = f"{LEGACY_MARK} " if club.is_legacy else ""
    tier_text = f" ({TIER_NAME[a.tier]}{TIER_EMOJI[a.tier]})" if a.tier != "normal" else ""
    seller = f"<@{a.seller.discord_id}>" if a.seller_id and a.seller else "**The bot** (weekly auction)"
    coins = money_name()
    lines = [f"Seller: {seller}"]
    if a.status == Auction.ACTIVE:
        if a.bid_count:
            lines.append(f"💰 Highest bid: **{a.bid:,}** {coins} by <@{a.bidder.discord_id}> ({a.bid_count} {'bid' if a.bid_count == 1 else 'bids'})")
        else:
            lines.append(f"No bids yet. Starting bid: **{a.start_price:,}** {coins}")
        if a.target_price:
            lines.append(f"🎯 Seller's target: **{a.target_price:,}** {coins}")
        lines.append(f"Next bid: at least **{auction_next_min(a):,}** {coins}. A bid of {AUCTION_MAX_BID:,} wins straight away.")
        ends = int(a.ends_at.timestamp())
        if a.is_bot:
            lines.append(f"⏰ Ends <t:{ends}:R> - the highest bidder wins.")
        else:
            lines.append(f"Listed <t:{int(a.created_at.timestamp())}:R>. The seller can end it any time, or it ends <t:{ends}:R>.")
        lines.append("Press **Bid** or use `/auction bid`.")
        color = GOLD if a.is_bot else (TIER_COLOR[a.tier] if a.tier != "normal" else discord.Color.blurple())
    elif a.status == Auction.SOLD:
        lines.append(f"🏆 Sold to <@{a.bidder.discord_id}> for **{a.bid:,}** {coins} after {a.bid_count} {'bid' if a.bid_count == 1 else 'bids'}.")
        color = GREEN
    elif a.status == Auction.CANCELLED:
        lines.append("↩️ Withdrawn by the seller.")
        color = RED
    else:
        lines.append("⌛ Ended with no bids." + ((" The club is back with the seller." if a.copy_taken else " The seller keeps the club.") if a.seller_id else ""))
        color = RED
    embed = discord.Embed(title=f"💰 {marks}{club.name}{tier_text}", description="\n".join(lines), color=color)
    embed.set_image(url="attachment://auction.png")
    embed.set_footer(text=f"Auction #{a.id}" + (" - weekly bot auction" if a.is_bot else ""))
    return embed


class AuctionBidModal(discord.ui.Modal, title="Place a bid"):
    amount = discord.ui.TextInput(label="Your bid in coins", placeholder="For example 500", max_length=12)

    def __init__(self, auction_id: int, after=None, minimum: int | None = None):
        super().__init__()
        self.auction_id = auction_id
        self.after = after  # something to run once the bid is done (the market uses it to redraw itself)
        if minimum:
            # show the lowest bid that is allowed right now, so nobody has to guess it
            box = discord.ui.TextInput(label=f"Your bid (at least {minimum:,})"[:45], placeholder=f"{minimum:,} or more"[:100], max_length=12)
            self.remove_item(self.amount)
            self.amount = box
            self.add_item(box)

    async def on_submit(self, interaction: discord.Interaction):
        text = re.sub(r"[,\s_]", "", str(self.amount.value))
        if not text.isdigit():
            await interaction.response.send_message("Please type a whole number, like 500.", ephemeral=True)
            return
        await bid_flow(interaction, self.auction_id, int(text))
        if self.after is not None:
            await self.after()

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error in an auction bid", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("Something went wrong.", ephemeral=True)


async def bid_modal(auction_id: int, after=None) -> "AuctionBidModal":
    """The bid pop-up, showing the lowest bid that is allowed right now (plain pop-up if the lookup fails)."""
    minimum = None
    try:
        a = await load_auction(auction_id)
        if a is not None and getattr(a, "status", None) == Auction.ACTIVE:
            minimum = auction_next_min(a)
    except Exception:
        log.warning("Could not look up the minimum bid", exc_info=True)
    return AuctionBidModal(auction_id, after=after, minimum=minimum)


class AuctionBidButton(discord.ui.DynamicItem[discord.ui.Button], template=r"catchcoins:auction:bid:(?P<id>[0-9]+)"):
    """The Bid button under an auction. It keeps working after the bot restarts."""

    def __init__(self, auction_id: int):
        super().__init__(
            discord.ui.Button(label="Bid", emoji="💰", style=discord.ButtonStyle.success, custom_id=f"catchcoins:auction:bid:{auction_id}")
        )
        self.auction_id = auction_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match, /):
        return cls(int(match["id"]))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await interaction.client.blacklist_check(interaction)

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(await bid_modal(self.auction_id))


def auction_view(auction_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(AuctionBidButton(auction_id))
    return view


async def auction_channel(bot, channel_id: int | None = None):
    if channel_id is None:
        channel_id = (await load_auction_settings()).channel_id
    if not channel_id:
        return None
    channel = bot.get_channel(channel_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(channel_id)
        except Exception:
            return None
    return channel


async def announce(bot, text: str, ping_ids=()) -> bool:
    """Say something in the auction channel, pinging only these players. Auctions never send DMs: if the channel can't be used
    the message is only written to the bot's log."""
    ids = [i for i in dict.fromkeys(ping_ids) if i]
    try:
        channel = await auction_channel(bot)
        if channel is None:
            raise RuntimeError("no auction channel")
        await channel.send(content=text, allowed_mentions=discord.AllowedMentions(users=[discord.Object(id=i) for i in ids]))
        return True
    except Exception:
        log.warning("Could not post in the auction channel: %s", text, exc_info=True)
    return False


async def post_listing(bot, auction):
    """Post the auction message (picture, details, Bid button). Raises if it can't."""
    channel = await auction_channel(bot)
    if channel is None:
        raise RuntimeError("no auction channel")
    club = auction.club
    data = await asyncio.to_thread(read_image, club)
    image = await asyncio.to_thread(build_spawn_image, data, club_kind(club, auction.tier), auction.tier)
    if auction.is_bot:
        content = f"🌟 **New bot auction: a {auction.tier} club!** The highest bidder when it ends wins it."
    else:
        content = f"💰 New auction from <@{auction.seller.discord_id}>!"
    role_id = (await load_auction_settings()).ping_role_id  # the role that is pinged for a new listing (set with /auction pingrole)
    mentions = discord.AllowedMentions.none()
    if role_id:
        content = f"<@&{role_id}> {content}"
        mentions = discord.AllowedMentions(users=False, roles=[discord.Object(id=role_id)])
    message = await channel.send(
        content=content,
        embed=auction_embed(auction),
        file=discord.File(io.BytesIO(image), filename="auction.png"),
        view=auction_view(auction.id),
        allowed_mentions=mentions,
    )
    auction.channel_id = channel.id
    auction.message_id = message.id
    await auction.asave(update_fields=["channel_id", "message_id"])


async def refresh_listing(bot, auction_id: int):
    """Update the auction message (new price, or marked as finished)."""
    try:
        auction = await load_auction(auction_id)
        if auction is None or not auction.channel_id or not auction.message_id:
            return
        channel = await auction_channel(bot, auction.channel_id)
        if channel is None:
            return
        view = auction_view(auction.id) if auction.status == Auction.ACTIVE else None
        await channel.get_partial_message(auction.message_id).edit(embed=auction_embed(auction), view=view)
    except Exception:
        log.warning("Could not update an auction message", exc_info=True)


async def announce_bid(bot, info: dict):
    auction = await load_auction(info["auction_id"])
    if auction is None:
        return
    club_text = auction_label(auction.club, auction.tier)
    bidder_id = auction.bidder.discord_id if auction.bidder_id else None
    if info["result"] is not None:
        await announce_result(bot, auction, info["result"], full_price=True, outbid=(info["outbid"], info["outbid_amount"]))
        return
    seller = f"<@{auction.seller.discord_id}> " if auction.seller_id else ""
    text = f"💰 {seller}<@{bidder_id}> bid **{info['amount']:,}** {money_name()} on {club_text} (auction #{auction.id})."
    pings = [auction.seller.discord_id if auction.seller_id else None, bidder_id]
    if info["outbid"]:
        text += f"\n<@{info['outbid']}> was outbid and their {info['outbid_amount']:,} {money_name()} have been refunded."
        pings.append(info["outbid"])  # the outbid player gets a ping
    await announce(bot, text, pings)
    await refresh_listing(bot, auction.id)


async def announce_result(bot, auction, result: dict, full_price: bool = False, outbid=None):
    """Post how an auction ended and update its message. Also counts quests for the winner."""
    club_text = auction_label(auction.club, auction.tier)
    seller = result.get("seller")
    pings = [seller]
    if result["kind"] == "sold":
        winner = result["winner"]
        pings.append(winner)
        if full_price:
            text = f"💥 <@{winner}> paid the full **{result['price']:,}** {money_name()} and won {club_text}!"
        elif result["how"] == "accepted":
            text = f"🤝 {f'<@{seller}> accepted ' if seller else 'The highest bid was accepted: '}<@{winner}>'s bid of **{result['price']:,}** {money_name()} and sold {club_text}."
        else:
            text = f"🏆 <@{winner}> won {club_text} for **{result['price']:,}** {money_name()}!"
        if seller:
            text += f"\n<@{seller}> got the coins."
        if outbid and outbid[0]:
            text += f"\n<@{outbid[0]}> was outbid and their {outbid[1]:,} {money_name()} have been refunded."
            pings.append(outbid[0])  # the outbid player gets a ping
    elif result["kind"] == "cancelled":
        if result.get("reason") == "copy_gone":
            text = f"⚠️ <@{seller}> no longer has that copy of {club_text}, so the auction was cancelled."
        else:
            text = f"↩️ <@{seller}> withdrew {club_text} from the auction."
        if result.get("refunded"):
            text += f"\n<@{result['refunded'][0]}> had the highest bid, and their {result['refunded'][1]:,} {money_name()} have been refunded."
            pings.append(result["refunded"][0])
    else:
        if seller:
            text = f"⌛ Nobody bid on {club_text}, so the auction ended" + (f" and the club is back with <@{seller}>." if auction.copy_taken else f". <@{seller}> keeps the club.")
        else:
            text = f"⌛ Nobody bid on the bot auction ({club_text}). {bot_auction_next_text(auction.tier)}"
    await announce(bot, text, pings)
    await refresh_listing(bot, auction.id)
    if result["kind"] == "sold":
        club = auction.club
        await fire_quest(
            result["winner"],
            {"kind": "auction_won", "tier": auction.tier, "xp": club_xp(bool(club.is_legacy), auction.tier)},
        )
        if seller:
            await fire_quest(seller, {"kind": "auction_sold", "price": int(result["price"])})


async def bid_flow(interaction: discord.Interaction, auction_id: int, amount: int):
    """A bid from the button or from /auction bid."""
    await interaction.response.defer(ephemeral=True)
    error, info = await place_bid(interaction.user.id, auction_id, amount)
    if error:
        await interaction.followup.send(error, ephemeral=True)
        return
    if info["result"] is not None:
        await interaction.followup.send(f"💥 You paid the full {amount:,} {money_name()} and won it!", ephemeral=True)
    else:
        await interaction.followup.send(f"✅ You're the highest bidder with **{amount:,}** {money_name()}. They're held until you're outbid or the auction ends.", ephemeral=True)
    await announce_bid(interaction.client, info)
    await fire_quest(interaction.user.id, {"kind": "auction_bid", "amount": amount}, interaction)


async def finish_auction(bot, auction_id: int, how: str, by_user_id: int | None = None):
    """End an auction and tell the channel. Returns an error text, or None."""
    error, result = await end_auction(auction_id, how, by_user_id)
    if error:
        return error
    auction = await load_auction(auction_id)
    await announce_result(bot, auction, result)
    return None


def uk_midnight(day) -> datetime:
    """The moment (UTC) when this date starts in UK time."""
    probe = datetime(day.year, day.month, day.day, 12, tzinfo=dt_timezone.utc)
    return datetime(day.year, day.month, day.day, tzinfo=dt_timezone.utc) - uk_offset(probe)


def bot_auctions_due(now: datetime | None = None) -> list:
    """The versions of the bot auctions that start today (UK time): a cosmic on Mondays, a prismatic on Thursdays and, one Thursday in four, an eclipse."""
    now = now or timezone.now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt_timezone.utc)
    today = (now + uk_offset(now)).date()
    due = []
    for weekday, tier, chance in BOT_AUCTION_SCHEDULE:
        if today.weekday() != weekday:
            continue
        if chance < 1 and random.Random(f"bot-auction-{tier}-{today.isoformat()}").random() >= chance:
            continue  # the same roll every time it is asked today
        due.append(tier)
    return due


def bot_auction_next_text(tier: str) -> str:
    """When the next bot auction of this version appears (for the "nobody bid" message)."""
    for weekday, name, chance in BOT_AUCTION_SCHEDULE:
        if name == tier:
            day = BOT_AUCTION_WEEKDAY[weekday]
            if chance < 1:
                return f"A new {tier} auction appears on some {day}s."
            return f"A new {tier} auction starts next {day}."
    return "A new one starts soon."


async def create_weekly_auction(bot, now: datetime | None = None) -> list:
    """Start the bot auctions that are due today (see BOT_AUCTION_SCHEDULE), each a random club from 100 coins, until midnight a week later.

    Each version starts at most once a day. Returns the auctions that were started."""
    config = await load_auction_settings()
    if not config.bot_auctions or not config.channel_id:
        return []
    now = now or timezone.now()
    due = bot_auctions_due(now)
    if not due:
        return []
    local_today = (now + uk_offset(now)).date()
    day_start = uk_midnight(local_today)
    ends_at = uk_midnight(local_today + timedelta(days=BOT_AUCTION_DAYS))
    started = []
    for tier in due:
        async with AUCTION_LOCK:
            if await Auction.objects.filter(is_bot=True, tier=tier, created_at__gte=day_start).aexists():
                continue
            running = {club_id async for club_id in Auction.objects.filter(is_bot=True, status=Auction.ACTIVE).values_list("club_id", flat=True)}
            ids = [club_id async for club_id in Club.objects.filter(enabled=True, is_secret=False).values_list("id", flat=True) if club_id not in running]
            if not ids:
                continue
            club = await Club.objects.filter(id=random.choice(ids)).afirst()
            auction = await Auction.objects.acreate(club=club, tier=tier, start_price=BOT_AUCTION_START, is_bot=True, ends_at=ends_at)
        auction = await load_auction(auction.id)
        try:
            await post_listing(bot, auction)
        except Exception:
            log.exception("Could not post the bot auction")
            await Auction.objects.filter(id=auction.id).adelete()  # tried again next minute
            continue
        started.append(auction)
    return started


async def run_auction_tick(bot):
    """Settle auctions that ran out of time and start the weekly bot auction when it is due."""
    due = [a async for a in Auction.objects.filter(status=Auction.ACTIVE, ends_at__lte=timezone.now()).values_list("id", flat=True)]
    for auction_id in due:
        try:
            await finish_auction(bot, auction_id, "expired")
        except Exception:
            log.exception("Could not end auction %s", auction_id)
    try:
        await create_weekly_auction(bot)
    except Exception:
        log.exception("The weekly bot auction failed")
    try:
        await ensure_bounties()  # swaps bounties nobody fed for 5 days and announces the clubs that just entered the Dark Void Market
    except Exception:
        log.exception("The bounty check failed")


# ---- the market picture
def time_left_text(moment) -> str:
    seconds = max(0, int((moment - timezone.now()).total_seconds()))
    days, rest = divmod(seconds, 86400)
    hours = rest // 3600
    if days:
        return f"{days}d {hours}h"
    minutes = (rest % 3600) // 60
    return f"{hours}h {minutes}m" if hours else f"{minutes}m"


def ago_text(moment) -> str:
    seconds = max(0, int((timezone.now() - moment).total_seconds()))
    if seconds < 60:
        return "just now"
    days, rest = divmod(seconds, 86400)
    if days:
        return f"{days}d ago"
    hours, rest = divmod(rest, 3600)
    return f"{hours}h ago" if hours else f"{rest // 60}m ago"


def kind_badge(club, tier: str) -> str:
    if tier != "normal":
        return TIER_NAME[tier].upper()
    if club.featured:
        return "FEATURED"
    return "LEGACY" if club.is_legacy else "NORMAL"


USERNAME_CACHE: dict[int, tuple[str | None, float]] = {}
USERNAME_CACHE_SECONDS = 600


async def lookup_username(bot, discord_id: int) -> str | None:
    """A player's Discord username (the @handle, which only has letters, numbers, _ and .), or None if it can't be found."""
    cached = USERNAME_CACHE.get(discord_id)
    if cached is not None and time.monotonic() - cached[1] < USERNAME_CACHE_SECONDS:
        return cached[0]
    name = None
    try:
        user = bot.get_user(discord_id) or await bot.fetch_user(discord_id)
        name = getattr(user, "name", None)
    except Exception:
        log.warning("Could not look up user %s", discord_id)
    USERNAME_CACHE[discord_id] = (name, time.monotonic())
    return name


def seller_text(a, names: dict) -> str:
    if not a.seller_id:
        return "Seller: the bot"
    name = names.get(a.seller.discord_id)
    return f"Seller: @{name}" if name else "Seller: unknown"


def leader_text(a, viewer_id: int, names: dict) -> str:
    """Who is winning an auction, as the market picture says it: "you're winning", their real username, or nothing."""
    if not a.bid_count or not a.bidder_id or a.bidder is None:
        return ""
    if a.bidder.discord_id == viewer_id:
        return "you're winning!"
    name = names.get(a.bidder.discord_id)
    return f"@{name}" if name else "unknown"


def build_market_image(entries) -> bytes:
    """One strip per auction, stacked under each other. Every club is drawn on the same background as when it spawns, so you can
    tell at a glance whether it is legacy, shiny, prismatic, cosmic or eclipse.
    entries: (club picture bytes, auction, seller text, who is leading - optional)."""
    theme = THEMES["dark"]
    pad, strip_h, gap, tile = 24, 170, 16, 150
    width = 1120
    weekly = bool(entries) and entries[0][1].is_bot
    bot_count = sum(1 for entry in entries if entry[1].is_bot)
    banner = 70 if weekly else 0
    height = pad + (banner + gap if weekly else 0) + len(entries) * strip_h + max(0, len(entries) - 1) * gap + pad
    canvas = Image.new("RGB", (width, height), theme["bg"])
    draw = ImageDraw.Draw(canvas, "RGBA")
    huge, big, mid, small = get_font(40), get_font(34), get_font(26), get_font(22)
    top = pad
    if weekly:
        auction = entries[0][1]
        draw.rounded_rectangle([pad, pad, width - pad, pad + banner], radius=20, fill=(214, 170, 50), outline=(255, 226, 140), width=3)
        draw.text((pad + 26, pad + 16), "WEEKLY BOT AUCTION" if bot_count == 1 else "WEEKLY BOT AUCTIONS", font=big, fill=(60, 40, 5))
        if bot_count == 1:  # with several the end time is on each strip
            ends = f"ends in {time_left_text(auction.ends_at)}"
            draw.text((width - pad - 26 - draw.textlength(ends, font=mid), pad + 20), ends, font=mid, fill=(60, 40, 5))
        top = pad + banner + gap
    for index, entry in enumerate(entries):
        data, a, seller = entry[:3]
        leading = entry[3] if len(entry) > 3 else ""
        y = top + index * (strip_h + gap)
        border = (214, 170, 50, 255) if a.is_bot else (70, 72, 92, 255)
        draw.rounded_rectangle([pad, y, width - pad, y + strip_h], radius=24, fill=theme["slot"], outline=border, width=3)
        picture = make_tile(data, (tile, tile), club_kind(a.club, a.tier), a.tier, radius=20)
        canvas.paste(picture, (pad + 10, y + 10), picture)
        x = pad + 10 + tile + 26
        right = width - pad - 28
        draw.text((x, y + 14), fit_text(draw, a.club.name, big, 470), font=big, fill=theme["text"])
        # tier label
        label = kind_badge(a.club, a.tier)
        icon = 22 if a.tier != "normal" else 0
        pill_w = int(draw.textlength(label, font=small) + 26 + (icon + 8 if icon else 0))
        draw.rounded_rectangle([x, y + 62, x + pill_w, y + 62 + 34], radius=17, fill=(0, 0, 0, 150))
        text_x = x + 13
        if icon:
            symbol = tier_icon(a.tier, icon)
            canvas.paste(symbol, (x + 13, y + 68), symbol)
            text_x += icon + 8
        draw.text((text_x, y + 66), label, font=small, fill=(255, 255, 255))
        bids = "no bids" if not a.bid_count else (f"{a.bid_count} bid" + ("" if a.bid_count == 1 else "s"))
        when = f"ends in {time_left_text(a.ends_at)}" if a.is_bot else f"listed {ago_text(a.created_at)}"
        draw.text((x, y + 106), fit_text(draw, f"#{a.id}  -  {bids}  -  {when}", small, 470), font=small, fill=(170, 172, 190))
        draw.text((x, y + 134), fit_text(draw, seller, mid, 470), font=mid, fill=(120, 190, 255))
        # price and progress towards the target (right side)
        price = f"{a.bid:,} coins" if a.bid_count else f"from {a.start_price:,}"
        caption = "highest bid" if a.bid_count else "starting bid"
        colour = (170, 172, 190)
        if leading:
            caption = f"highest bid - {leading}"
            colour = (120, 224, 150) if leading == "you're winning!" else (200, 204, 224)
        caption = fit_text(draw, caption, small, 420)
        draw.text((right - draw.textlength(price, font=huge), y + 14), price, font=huge, fill=(238, 196, 70))
        draw.text((right - draw.textlength(caption, font=small), y + 62), caption, font=small, fill=colour)
        if a.target_price:
            bar_w, bar_x = 300, right - 300
            done = min(1.0, (a.bid or 0) / a.target_price)
            draw.rounded_rectangle([bar_x, y + 104, bar_x + bar_w, y + 120], radius=8, fill=(60, 62, 80, 255))
            if done > 0:
                draw.rounded_rectangle([bar_x, y + 104, bar_x + max(16, int(bar_w * done)), y + 120], radius=8, fill=(238, 196, 70, 255))
            note = f"target {a.target_price:,}" if done < 1 else f"target {a.target_price:,} reached"
            draw.text((right - draw.textlength(note, font=small), y + 130), note, font=small, fill=(170, 172, 190))
    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


async def load_market() -> list:
    """Running auctions: the weekly bot auction first, then the ones that end soonest."""
    rows = [a async for a in Auction.objects.select_related("club", "seller", "bidder").filter(status=Auction.ACTIVE, club__enabled=True)]
    rows.sort(key=lambda a: (not a.is_bot, a.ends_at, a.id))
    return rows


class AuctionMarketView(PagedView):
    """/auction market: the running auctions, five to a page, one strip each. Pick one in the list to bid on it or look closer."""

    def __init__(self, user_id: int, auctions: list, bot):
        super().__init__(user_id, -(-len(auctions) // AUCTION_PER_PAGE), {})
        self.auctions = auctions
        self.bot = bot
        self.selected: int | None = None
        self.balance: int | None = None  # the viewer's coins, refreshed every time the market is drawn
        self.look = discord.ui.Select(placeholder="Pick an auction to bid on or look at...", options=[discord.SelectOption(label="-", value="0")], row=1)
        self.look.callback = self.pick_pressed
        self.add_item(self.look)
        self.sync_select()

    def page_items(self) -> list:
        start = self.page * AUCTION_PER_PAGE
        return self.auctions[start : start + AUCTION_PER_PAGE]

    def sync_select(self):
        items = self.page_items()
        if self.selected not in [a.id for a in items]:
            self.selected = items[0].id if items else None
        self.look.options = [
            discord.SelectOption(
                label=f"#{a.id} {a.club.name} ({tier_label(a.tier)})"[:100],
                value=str(a.id),
                description=(f"Highest bid {a.bid:,}" if a.bid_count else f"Starting bid {a.start_price:,}")[:100],
                default=a.id == self.selected,
            )
            for a in items
        ] or [discord.SelectOption(label="-", value="0")]

    def make_embed(self) -> discord.Embed:
        money = f"💰 Your balance: **{self.balance:,}** {settings.currency_name}\n\n" if self.balance is not None and settings.currency_name else ""
        embed = discord.Embed(
            title="💰 Auction market",
            description=money + "Pick an auction in the list, then press **Bid**.",
            color=GOLD,
        )
        embed.set_image(url="attachment://market.png")
        embed.set_footer(text=f"Page {self.page + 1}/{self.pages} - {len(self.auctions)} running")
        return embed

    async def render(self):
        items = self.page_items()
        try:
            me, _ = await Player.objects.aget_or_create(discord_id=self.user_id)
            self.balance = int(me.money)
        except Exception:
            log.warning("Could not read the viewer's balance for the market", exc_info=True)
        names = {}
        for a in items:
            if a.seller_id and a.seller.discord_id not in names:
                names[a.seller.discord_id] = await lookup_username(self.bot, a.seller.discord_id)
        for a in items:
            if a.bid_count and a.bidder_id and a.bidder is not None and a.bidder.discord_id not in names and a.bidder.discord_id != self.user_id:
                names[a.bidder.discord_id] = await lookup_username(self.bot, a.bidder.discord_id)
        entries = []
        for a in items:
            try:
                data = await asyncio.to_thread(read_image, a.club)
            except Exception:
                log.exception("Could not read a club picture for the market")
                data = b""
            entries.append((data, a, seller_text(a, names), leader_text(a, self.user_id, names)))
        png = await asyncio.to_thread(build_market_image, entries)
        return self.make_embed(), discord.File(io.BytesIO(png), filename="market.png")

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your market view. Run /auction market yourself!", ephemeral=True)
            return False
        return True

    async def show(self, interaction: discord.Interaction):
        self.update_buttons()
        self.sync_select()
        await interaction.response.defer()
        embed, file = await self.render()
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)

    async def reload(self):
        """After a bid: get the newest prices and redraw the market."""
        if self.message is None:
            return
        try:
            self.auctions = await load_market()
            self.pages = max(1, -(-len(self.auctions) // AUCTION_PER_PAGE))
            self.page = min(self.page, self.pages - 1)
            self.update_buttons()
            self.sync_select()
            embed, file = await self.render()
            await self.message.edit(embed=embed, attachments=[file], view=self)
        except Exception:
            log.warning("Could not refresh the market after a bid", exc_info=True)

    async def pick_pressed(self, interaction: discord.Interaction):
        self.selected = int(self.look.values[0])
        self.sync_select()
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="Bid", emoji="💰", style=discord.ButtonStyle.success, row=2)
    async def bid_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.selected:
            await interaction.response.send_message("Pick an auction in the list first.", ephemeral=True)
            return
        await interaction.response.send_modal(await bid_modal(self.selected, after=self.reload))

    @discord.ui.button(label="Look closer", emoji="🔍", style=discord.ButtonStyle.secondary, row=2)
    async def look_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        auction = await load_auction(self.selected) if self.selected else None
        if auction is None:
            await interaction.response.send_message("That auction isn't there any more.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        embed = auction_embed(auction)
        if auction.bid_count and auction.bidder_id and auction.bidder is not None:
            if auction.bidder.discord_id == interaction.user.id:
                leader = "You - you're winning!"
            else:
                handle = await lookup_username(self.bot, auction.bidder.discord_id)
                leader = f"@{handle}" if handle else "unknown"
            embed.add_field(name="Highest bidder", value=leader, inline=False)
        try:
            data = await asyncio.to_thread(read_image, auction.club)
            image = await asyncio.to_thread(build_spawn_image, data, club_kind(auction.club, auction.tier), auction.tier)
            file = discord.File(io.BytesIO(image), filename="auction.png")
        except Exception:
            log.exception("Could not draw the auction picture")
            file = None
        if auction.channel_id and auction.message_id and interaction.guild_id:
            embed.add_field(
                name="Auction message",
                value=f"[Go to the auction message](https://discord.com/channels/{interaction.guild_id}/{auction.channel_id}/{auction.message_id})",
                inline=False,
            )
        if file is not None:
            await interaction.followup.send(embed=embed, file=file, ephemeral=True)
        else:
            embed.set_image(url=None)
            await interaction.followup.send(embed=embed, ephemeral=True)


class AuctionConfirmView(discord.ui.View):
    """A Yes / No for something you can't take back. `action` is an async function that gets the button's interaction."""

    def __init__(self, user_id: int, action, yes_label: str = "Confirm", yes_emoji: str | None = None):
        super().__init__(timeout=60)
        self.user_id = user_id
        self.action = action
        self.confirm_button.label = yes_label
        if yes_emoji:
            self.confirm_button.emoji = yes_emoji

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't for you.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.success)
    async def confirm_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="Working on it...", view=None)
        await self.action(interaction)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="Cancelled.", view=None)


def parse_club_tier(value: str):
    club_part, _, tier = value.partition(":")
    try:
        return int(club_part), (tier or "normal")
    except ValueError:
        return None, None


class AuctionGroup(commands.GroupCog, name=AUCTION_GROUP):
    """Auctions: sell clubs to other players, or bid on theirs."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_dynamic_items(AuctionBidButton)
        self.auction_tick.start()

    async def cog_unload(self):
        self.auction_tick.cancel()
        try:
            self.bot.remove_dynamic_items(AuctionBidButton)
        except Exception:
            pass

    @tasks.loop(seconds=AUCTION_CHECK_SECONDS)
    async def auction_tick(self):
        try:
            await run_auction_tick(self.bot)
        except Exception:
            log.exception("The auction check failed")

    @auction_tick.before_loop
    async def before_tick(self):
        await self.bot.wait_until_ready()

    # ---- sell
    @app_commands.command(name="sell")
    @app_commands.describe(
        club="Which copy of one of your clubs to sell",
        start=f"The lowest first bid ({AUCTION_MIN_PRICE}-{AUCTION_MAX_BID:,} coins)",
        target="The price you hope to get. Bidders see it as a guide (it must be at least the starting bid)",
    )
    async def sell(
        self,
        interaction: discord.Interaction,
        club: str,
        start: app_commands.Range[int, AUCTION_MIN_PRICE, AUCTION_MAX_BID],
        target: app_commands.Range[int, AUCTION_MIN_PRICE, AUCTION_MAX_BID],
    ):
        """Put one of your clubs up for auction. It costs 100 coins to list."""
        club_id, tier = parse_club_tier(club)
        if club_id is None:
            await interaction.response.send_message("Please pick a club from the list that appears as you type.", ephemeral=True)
            return
        if target < start:
            await interaction.response.send_message("Your target can't be lower than your starting bid.", ephemeral=True)
            return
        error, found, row = await check_listing(interaction.user.id, club_id, tier)
        if error:
            await interaction.response.send_message(error, ephemeral=True)
            return
        text = (
            f"List {auction_label(found, tier)} for auction?\n"
            f"Starting bid **{start:,}**, your target **{target:,}** {money_name()}.\n"
            f"It costs **{AUCTION_LIST_COST} {money_name()}** (not refunded, even if you withdraw it). "
            "The copy stays in your collection until it sells, but you can't use it for anything else (like a bounty or a rank up) meanwhile. It's taken when the auction ends with a winner.\n"
            "End it any time with `/auction accept` (once someone has bid) or `/auction cancel` (a bidder gets their coins back). "
            f"After {AUCTION_MAX_DAYS} days it ends by itself: the highest bidder wins, or you keep it."
        )

        async def do_list(button_interaction: discord.Interaction):
            error, auction = await create_listing(interaction.user.id, club_id, tier, start, target)
            if error:
                await button_interaction.edit_original_response(content=error)
                return
            try:
                await post_listing(interaction.client, auction)
            except Exception:
                log.exception("Could not post the auction")
                await abort_listing(auction.id)
                await button_interaction.edit_original_response(
                    content="I couldn't post in the auction channel (is my access still there?), so nothing was listed and you weren't charged."
                )
                return
            await button_interaction.edit_original_response(content=f"✅ Listed as auction **#{auction.id}** in <#{auction.channel_id}>.")
            await fire_quest(interaction.user.id, {"kind": "auction_list"}, button_interaction)

        await interaction.response.send_message(text, view=AuctionConfirmView(interaction.user.id, do_list, "List it"), ephemeral=True)

    @sell.autocomplete("club")
    async def sell_autocomplete(self, interaction: discord.Interaction, current: str):
        player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
        if player is None:
            return []
        rows = ClubOwnership.objects.filter(player=player, club__enabled=True, count__gte=2)  # you need 2 copies in total to sell one
        if current:
            rows = rows.filter(club__name__icontains=current)
        listed = await listed_copies(player)
        choices = []
        async for row in rows.select_related("club").order_by("club__name")[:60]:
            if row.count - sum(n for (cid, _t), n in listed.items() if cid == row.club_id) < 2:
                continue  # copies already in an auction don't count
            for tier in AUCTION_TIERS:
                amount = copies_of(row, tier) - listed.get((row.club_id, tier), 0)
                if amount > 0:
                    extra = "" if tier == "normal" else f" - {TIER_EMOJI[tier]} {TIER_NAME[tier]}"
                    choices.append(app_commands.Choice(name=f"{row.club.name}{extra} (x{amount})"[:100], value=f"{row.club_id}:{tier}"))
            if len(choices) >= 25:
                break
        return choices[:25]

    # ---- market
    @app_commands.command(name="market")
    async def market(self, interaction: discord.Interaction):
        """See every running auction, with each club on its rarity background."""
        await interaction.response.defer()
        auctions = await load_market()
        if not auctions:
            await interaction.followup.send("No auctions are running right now. Start one with `/auction sell`!")
            return
        view = AuctionMarketView(interaction.user.id, auctions, interaction.client)
        embed, file = await view.render()
        view.message = await interaction.followup.send(
            embed=embed, file=file, view=view, wait=True, allowed_mentions=discord.AllowedMentions.none()
        )

    # ---- bid
    @app_commands.command(name="bid")
    @app_commands.describe(auction="Which auction", amount=f"Your bid in coins (up to {AUCTION_MAX_BID:,})")
    async def bid(self, interaction: discord.Interaction, auction: str, amount: app_commands.Range[int, 1, AUCTION_MAX_BID]):
        """Bid on an auction. Your coins are held until you're outbid or it ends."""
        try:
            auction_id = int(auction)
        except ValueError:
            await interaction.response.send_message("Please pick an auction from the list that appears as you type.", ephemeral=True)
            return
        await bid_flow(interaction, auction_id, amount)

    @bid.autocomplete("auction")
    async def bid_autocomplete(self, interaction: discord.Interaction, current: str):
        rows = Auction.objects.select_related("club").filter(status=Auction.ACTIVE)
        if current:
            number = current.lstrip("#")
            rows = rows.filter(Q(club__name__icontains=current) | Q(id=int(number))) if number.isdigit() else rows.filter(club__name__icontains=current)
        choices = []
        async for a in rows.order_by("ends_at")[:25]:
            now = f"{a.bid:,}" if a.bid_count else f"from {a.start_price:,}"
            choices.append(app_commands.Choice(name=f"#{a.id} {a.club.name} ({tier_label(a.tier)}) - {now}"[:100], value=str(a.id)))
        return choices

    # ---- mine
    @app_commands.command(name="mine")
    async def mine(self, interaction: discord.Interaction):
        """See your running auctions and the auctions you're winning."""
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        selling = [a async for a in Auction.objects.select_related("club", "bidder").filter(seller=player, status=Auction.ACTIVE).order_by("id")]
        leading = [a async for a in Auction.objects.select_related("club").filter(bidder=player, status=Auction.ACTIVE).order_by("id")]
        won = await Auction.objects.filter(bidder=player, status=Auction.SOLD).acount()
        lines = []
        if selling:
            lines.append("**Selling**")
            for a in selling:
                now = f"highest bid **{a.bid:,}** by <@{a.bidder.discord_id}>" if a.bid_count else f"no bids (from {a.start_price:,})"
                lines.append(f"`#{a.id}` {auction_label(a.club, a.tier)} - {now}, target {a.target_price:,}" if a.target_price else f"`#{a.id}` {auction_label(a.club, a.tier)} - {now}")
        if leading:
            lines.append("**You're winning**")
            for a in leading:
                lines.append(f"`#{a.id}` {auction_label(a.club, a.tier)} - your bid **{a.bid:,}** is the highest")
        if not lines:
            lines.append("You have no running auctions and no bids right now.")
        embed = discord.Embed(title="💰 Your auctions", description="\n".join(lines), color=GOLD)
        embed.set_footer(text=f"Auctions won so far: {won}")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ---- accept / cancel
    async def own_auction_choices(self, interaction, current: str, with_bids: bool):
        player = await Player.objects.filter(discord_id=interaction.user.id).afirst()
        if player is None:
            return []
        rows = Auction.objects.select_related("club").filter(seller=player, status=Auction.ACTIVE)
        rows = rows.filter(bid_count__gt=0) if with_bids else rows
        if current:
            rows = rows.filter(club__name__icontains=current)
        choices = []
        if not with_bids:
            # the weekly bot auction you're winning: you can take your bid back
            mine = Auction.objects.select_related("club").filter(is_bot=True, status=Auction.ACTIVE, bidder=player)
            if current:
                mine = mine.filter(club__name__icontains=current)
            async for a in mine:
                choices.append(
                    app_commands.Choice(name=f"#{a.id} Weekly bot auction: take back your bid of {a.bid:,} ({a.club.name})"[:100], value=str(a.id))
                )
        async for a in rows.order_by("id")[:25]:
            now = f"highest bid {a.bid:,}" if a.bid_count else "no bids"
            choices.append(app_commands.Choice(name=f"#{a.id} {a.club.name} ({tier_label(a.tier)}) - {now}"[:100], value=str(a.id)))
        return choices[:25]

    @app_commands.command(name="accept")
    @app_commands.describe(auction="Which of your auctions to end now")
    async def accept(self, interaction: discord.Interaction, auction: str):
        """End your auction now and sell to the highest bidder."""
        try:
            auction_id = int(auction)
        except ValueError:
            await interaction.response.send_message("Please pick one of your auctions from the list.", ephemeral=True)
            return
        found = await load_auction(auction_id)
        if found is None or found.status != Auction.ACTIVE or not found.seller_id or found.seller.discord_id != interaction.user.id:
            await interaction.response.send_message("That isn't one of your running auctions.", ephemeral=True)
            return
        if found.bid_count < 1:
            await interaction.response.send_message("Nobody has bid yet, so there's nothing to accept. You can `/auction cancel` it instead.", ephemeral=True)
            return

        async def do_accept(button_interaction: discord.Interaction):
            error = await finish_auction(interaction.client, auction_id, "accepted", interaction.user.id)
            await button_interaction.edit_original_response(content=error or f"🤝 Sold to the highest bidder for **{found.bid:,}** {money_name()}.")

        await interaction.response.send_message(
            f"Sell {auction_label(found.club, found.tier)} to <@{found.bidder.discord_id}> for **{found.bid:,}** {money_name()} right now?",
            view=AuctionConfirmView(interaction.user.id, do_accept, "Sell it"),
            ephemeral=True,
        )

    @accept.autocomplete("auction")
    async def accept_autocomplete(self, interaction: discord.Interaction, current: str):
        return await self.own_auction_choices(interaction, current, True)

    @app_commands.command(name="cancel")
    @app_commands.describe(auction="Your auction to take back, or the weekly bot auction you want your bid back from")
    async def cancel(self, interaction: discord.Interaction, auction: str):
        """Take your club back from the auction (a bidder is refunded), or take back your bid on the weekly bot auction."""
        try:
            auction_id = int(auction)
        except ValueError:
            await interaction.response.send_message("Please pick one of your auctions from the list.", ephemeral=True)
            return
        found = await load_auction(auction_id)
        if found is not None and found.is_bot and found.status == Auction.ACTIVE:
            if not found.bidder_id or found.bidder.discord_id != interaction.user.id:
                await interaction.response.send_message("You aren't the highest bidder on the weekly bot auction, so there's no bid of yours to take back.", ephemeral=True)
                return

            async def do_withdraw(button_interaction: discord.Interaction):
                error, info = await withdraw_bid(interaction.user.id, auction_id)
                if error:
                    await button_interaction.edit_original_response(content=error)
                    return
                await button_interaction.edit_original_response(content=f"↩️ Your bid is taken back and your **{info['amount']:,}** {money_name()} have been refunded.")
                await announce_withdrawal(interaction.client, info)

            await interaction.response.send_message(
                f"Take back your bid of **{found.bid:,}** {money_name()} on {auction_label(found.club, found.tier)}? "
                f"You'll get your coins back and the auction goes back to {found.start_price:,} with no bids. You can bid again later.",
                view=AuctionConfirmView(interaction.user.id, do_withdraw, "Take it back"),
                ephemeral=True,
            )
            return
        if found is None or found.status != Auction.ACTIVE or not found.seller_id or found.seller.discord_id != interaction.user.id:
            await interaction.response.send_message("That isn't one of your running auctions.", ephemeral=True)
            return

        async def do_cancel(button_interaction: discord.Interaction):
            error = await finish_auction(interaction.client, auction_id, "cancelled", interaction.user.id)
            await button_interaction.edit_original_response(content=error or ("↩️ Withdrawn. The club is back in your collection." if found.copy_taken else "↩️ Withdrawn. The club never left your collection."))

        warning = f"\n<@{found.bidder.discord_id}> has bid **{found.bid:,}** {money_name()}: they get it all back." if found.bid_count > 0 and found.bidder_id else ""
        await interaction.response.send_message(
            f"Take {auction_label(found.club, found.tier)} back? The {AUCTION_LIST_COST} {money_name()} listing fee isn't refunded.{warning}",
            view=AuctionConfirmView(interaction.user.id, do_cancel, "Take it back"),
            ephemeral=True,
        )

    @cancel.autocomplete("auction")
    async def cancel_autocomplete(self, interaction: discord.Interaction, current: str):
        return await self.own_auction_choices(interaction, current, False)

    # ---- channel
    @app_commands.command(name="pingrole")
    @app_commands.describe(role="The role to ping for new auctions and the weekly bot auction (leave empty to turn it off)")
    async def pingrole(self, interaction: discord.Interaction, role: discord.Role | None = None):
        """Admins: ping a role when a new auction is listed or the weekly bot auction starts."""
        allowed = await is_admin(interaction)
        if not allowed and interaction.guild is not None:
            allowed = bool(getattr(interaction.user, "guild_permissions", None) and interaction.user.guild_permissions.manage_guild)
        if not allowed:
            await interaction.response.send_message("Only admins (Manage Server) can set the auction ping role.", ephemeral=True)
            return
        config = await load_auction_settings()
        config.ping_role_id = role.id if role is not None else None
        await config.asave(update_fields=["ping_role_id"])
        if role is None:
            await interaction.response.send_message("✅ New auctions won't ping anyone any more.", ephemeral=True)
        else:
            await interaction.response.send_message(f"✅ {role.mention} will be pinged for new auctions and the weekly bot auction.", ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @app_commands.command(name="channel")
    @app_commands.describe(channel="Where auctions, bids and results are posted")
    async def channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        """Admins: choose the channel for auctions and bids."""
        allowed = await is_admin(interaction)
        if not allowed and interaction.guild is not None:
            allowed = bool(getattr(interaction.user, "guild_permissions", None) and interaction.user.guild_permissions.manage_guild)
        if not allowed:
            await interaction.response.send_message("Only admins (Manage Server) can set the auction channel.", ephemeral=True)
            return
        me = channel.guild.me if channel.guild is not None else None
        if me is not None:
            perms = channel.permissions_for(me)
            missing = [name for name, ok in (("Send Messages", perms.send_messages), ("Embed Links", perms.embed_links), ("Attach Files", perms.attach_files)) if not ok]
            if missing:
                await interaction.response.send_message(f"I need these permissions in {channel.mention} first: {', '.join(missing)}.", ephemeral=True)
                return
        config = await load_auction_settings()
        config.channel_id = channel.id
        await config.asave(update_fields=["channel_id"])
        await interaction.response.send_message(f"✅ Auctions will be posted in {channel.mention}.", ephemeral=True)


# ---------------------------------------------------------------------------
# Red Card Run: /redcard run (a menu to choose a normal or an extreme run)
# ---------------------------------------------------------------------------

REDCARD_GROUP = "redcard"
RC_KEY = "catchcoins_redcard"  # per player: {"last_normal": ISO time, "extreme_day": UK date, "extreme_used": runs started that day}
RC_CARDS = 10  # cards on the board
RC_IDLE_SECONDS = 300  # a run nobody touches for this long is cashed out for the player
RC_DEFAULT_RED = {"normal": 1, "extreme": 5}  # used when the settings can't be read
RC_TITLES = {"normal": "Red Card Run", "extreme": "EXTREME Red Card Run"}
RC_ACTIVE: set[int] = set()  # players who have a run open right now (a player has one run at a time)


def rc_state(extra_data) -> dict:
    raw = (extra_data or {}).get(RC_KEY)
    return dict(raw) if isinstance(raw, dict) else {}


async def load_redcard_settings():
    row = await RedCardSettings.objects.afirst()
    if row is None:
        row = await RedCardSettings.objects.acreate()
    return row


class RolledClub:
    """A club that turned up behind a "random club" card. It has the same fields as a prize row, so the same code draws and gives it."""

    reward_type = "club"
    coins = 0
    item = ""
    item_quantity = 1
    club_quantity = 1
    name = ""
    emoji = ""
    compensation_coins = 0
    image = None
    weight = 1
    enabled = True
    mode = "both"

    def __init__(self, club, tier: str):
        self.club = club
        self.club_variant = tier if tier in TIER_NAME else "normal"
        self.id = f"club:{club.id}:{self.club_variant}"


def rc_prize_usable(prize) -> bool:
    """Can this prize really be handed out? (A prize that can't is simply never put on the board.)"""
    if prize.weight < 1:
        return False
    if prize.reward_type == "coins":
        return bool(prize.coins) and bool(settings.currency_name)
    if prize.reward_type == "random_club":
        return True  # whether there are clubs to pick is checked in load_redcard_prizes
    if prize.reward_type == "item":
        spec = SHOP_ITEMS.get(prize.item)
        return spec is not None and not (spec.get("limit_week") or spec.get("limit_day") or spec.get("spotlight") or spec.get("instant"))
    return False


async def load_redcard_prizes(mode: str) -> list:
    rows = RedCardPrize.objects.filter(enabled=True, mode__in=(mode, "both"))
    prizes = [prize async for prize in rows if rc_prize_usable(prize)]
    if any(prize.reward_type == "random_club" for prize in prizes) and not await Club.objects.filter(enabled=True).aexists():
        prizes = [prize for prize in prizes if prize.reward_type != "random_club"]  # no clubs to give
    return prizes


def rc_red_count(cfg, mode: str) -> int:
    try:
        wanted = int(cfg.extreme_red_cards if mode == "extreme" else cfg.normal_red_cards)
    except (TypeError, ValueError):
        wanted = RC_DEFAULT_RED[mode]
    return max(1, min(RC_CARDS - 1, wanted))


async def deal_redcard_board(prizes: list, red_cards: int) -> list:
    """The 10 cards, dealt before anything is flipped: None is a red card, anything else is the prize behind that card.

    A "random club" card holds a club picked exactly like /guess club picks one (legacy and featured clubs weigh the same as
    when they spawn, and the shiny / prismatic / cosmic / eclipse chances are the spawn chances). Clubs on one board are different.
    """
    reds = set(random.sample(range(RC_CARDS), red_cards))
    weights = [max(1, int(prize.weight)) for prize in prizes]
    cards = [None if index in reds else random.choices(prizes, weights=weights, k=1)[0] for index in range(RC_CARDS)]
    wanted = [index for index, card in enumerate(cards) if card is not None and card.reward_type == "random_club"]
    if wanted:
        picks: list = []
        while len(picks) < len(wanted):
            batch = await pick_clubs(len(wanted) - len(picks))
            if not batch:
                break
            picks += batch
        others = [prize for prize in prizes if prize.reward_type != "random_club"]
        for position, index in enumerate(wanted):
            if position < len(picks):
                cards[index] = RolledClub(*picks[position])
            elif others:
                cards[index] = random.choices(others, weights=[max(1, int(prize.weight)) for prize in others], k=1)[0]
    return cards


def rc_prize_title(prize) -> str:
    return (prize.name or "").strip() or reward_name(prize)


def rc_prize_line(prize) -> str:
    return f"{reward_emoji(prize)} {rc_prize_title(prize)}"


def rc_pot_lines(prizes: list) -> list[str]:
    """What you have won so far, one line per kind of prize (coins are added up)."""
    coins = sum(int(prize.coins or 0) for prize in prizes if prize.reward_type == "coins" and not (prize.name or "").strip())
    lines = [f"🪙 {coins} {money_name()}"] if coins else []
    counts: dict[str, int] = {}
    for prize in prizes:
        if prize.reward_type == "coins" and not (prize.name or "").strip():
            continue
        line = rc_prize_line(prize)
        counts[line] = counts.get(line, 0) + 1
    lines += [f"{line}" + (f" x{count}" if count > 1 else "") for line, count in counts.items()]
    return lines


async def rc_begin(user_id: int, mode: str, cfg):
    """Check the cooldown (normal) or the daily limit (extreme) and start the run.

    Returns (error text or None, what the player's record looked like before, so a run that can't be drawn can be undone).
    """
    now = timezone.now()
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        data = dict(player.extra_data or {})
        before = rc_state(data)
        state = dict(before)
        if mode == "normal":
            last = scout_time(state.get("last_normal"))
            wait = timedelta(minutes=max(0, int(cfg.normal_cooldown_minutes or 0)))
            if last is not None and last + wait > now:
                return f"Your next **/{REDCARD_GROUP} run** is ready <t:{int((last + wait).timestamp())}:R>.", before
            state["last_normal"] = now.isoformat()
        else:
            today = uk_today()
            used = int(state.get("extreme_used", 0) or 0) if state.get("extreme_day") == today else 0
            if used >= max(1, int(cfg.extreme_daily_limit or 1)):
                return f"You've used your extreme **/{REDCARD_GROUP} run** for today. It comes back <t:{int(lottery_reset().timestamp())}:R> (midnight UK time).", before
            state["extreme_day"] = today
            state["extreme_used"] = used + 1
        data[RC_KEY] = state
        player.extra_data = data
        await player.asave(update_fields=["extra_data"])
    return None, before


async def rc_set_state(user_id: int, state: dict):
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        player.extra_data = {**(player.extra_data or {}), RC_KEY: state}
        await player.asave(update_fields=["extra_data"])


async def rc_end_cooldown(user_id: int, mode: str):
    """A normal run's cooldown counts from the moment the run ends."""
    if mode != "normal":
        return
    try:
        async with user_lock(user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=user_id)
            state = rc_state(player.extra_data)
            state["last_normal"] = timezone.now().isoformat()
            player.extra_data = {**(player.extra_data or {}), RC_KEY: state}
            await player.asave(update_fields=["extra_data"])
    except Exception:
        log.exception("Could not start the Red Card Run cooldown")


async def rc_give_prizes(user_id: int, won: list) -> list:
    """Hand over everything a run won. Returns [(prize, result)] in the same order."""
    results = []
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        raw = (player.extra_data or {}).get(QSTATS_KEY)
        stats = dict(raw) if isinstance(raw, dict) else {}
        for prize in won:
            try:
                result = await give_pass_reward(player, stats, prize)
            except Exception:
                log.exception("Could not give a Red Card Run prize")
                result = {"given": False, "note": "Something went wrong giving this.", "xp": 0, "club": None, "new": False, "coins": 0, "extra": ""}
            results.append((prize, result))
        await player.asave(update_fields=["extra_data"])
    return results


def rc_result_lines(results: list) -> list[str]:
    lines = []
    for prize, result in results:
        text = rc_prize_line(prize)
        if result.get("given"):
            if result.get("new"):
                text += " 🆕"
        else:
            text += f" - {result.get('note') or 'could not be given'}"
            if result.get("coins"):
                text += f" (+{result['coins']} {money_name()} instead)"
        lines.append(text)
    return lines


def read_field_file(field) -> bytes | None:
    """The bytes of an uploaded picture field, or None if there is none (or it can't be read)."""
    try:
        if not field:
            return None
        with field.open("rb") as f:
            return f.read()
    except Exception:
        log.exception("Could not read a Red Card Run picture")
        return None


def rc_read_images(board: list, cfg, mode: str) -> dict:
    """Every picture a run needs, read once: {"red", "back", prize.id: picture}."""
    images: dict = {"red": read_field_file(cfg.red_card_image)}
    back = read_field_file(cfg.extreme_card_back_image) if mode == "extreme" else None
    images["back"] = back or read_field_file(cfg.card_back_image)
    for prize in board:
        if prize is None or prize.id in images:
            continue
        data = None
        try:
            if prize.reward_type == "club":
                data = read_image(prize.club) if prize.club is not None else None
            else:
                data = read_field_file(prize.image)
        except Exception:
            log.exception("Could not read a prize picture")
        images[prize.id] = data
    return images


def rc_paste_cover(canvas, data: bytes, box, radius: int):
    """An uploaded picture filling a rounded box."""
    x0, y0, x1, y1 = box
    with Image.open(io.BytesIO(data)) as source:
        art = ImageOps.fit(source.convert("RGBA"), (x1 - x0, y1 - y0), Image.Resampling.LANCZOS)
    mask = Image.new("L", art.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, art.width - 1, art.height - 1], radius=radius, fill=255)
    canvas.paste(art, (x0, y0), mask)


def draw_red_card_picture(draw, box, fill=(210, 30, 40)):
    """A plain red card (used when no picture was uploaded)."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    cw = int(min(w * 0.55, h * 0.42))
    ch = int(cw * 1.4)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    draw.rounded_rectangle([cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2], radius=14, fill=fill, outline=(255, 255, 255), width=4)


def build_redcard_image(board: list, flipped, theme: dict, images: dict, mode: str, status: str, reveal: bool = False) -> bytes:
    """The board, drawn like a /club gallery page: two rows of five slots. Face-down cards show their number, turned-over cards
    show the prize (or the red card). `reveal` turns everything over at the end, dimming the cards you hadn't flipped."""
    cols, rows = 5, 2
    sw, sh, pad, header = GALLERY_SLOT_W, GALLERY_SLOT_H, GALLERY_PAD, GALLERY_HEADER
    width = cols * sw + (cols + 1) * pad
    height = header + rows * sh + (rows + 1) * pad
    canvas = Image.new("RGB", (width, height), theme["bg"])
    draw = ImageDraw.Draw(canvas, "RGBA")
    flipped = set(flipped)
    small_font, title_font, count_font = get_font(30), get_font(58), get_font(44)
    name_font, number_font, mark_font = get_font(23), get_font(30), get_font(100)
    reds = sum(1 for card in board if card is None)
    count_text = f"{len(flipped)}/{RC_CARDS - reds}"
    count_width = draw.textlength(count_text, font=count_font)
    draw.text((pad, 14), f"{RC_TITLES.get(mode, 'Red Card Run').upper()}  -  {reds} RED CARD{'S' if reds != 1 else ''} IN {RC_CARDS}", font=small_font, fill=theme["accent"])
    draw.text((pad, 52), fit_text(draw, status.upper(), title_font, int(width - count_width - 3 * pad)), font=title_font, fill=theme["text"])
    draw.text((width - pad - count_width, 62), count_text, font=count_font, fill=theme["accent"])
    draw.line([(pad, header - 8), (width - pad, header - 8)], fill=theme["line"], width=4)
    back_fill = tuple(int(a * 0.72 + b * 0.28) for a, b in zip(theme["slot"], theme["accent"]))
    if mode == "extreme":
        back_fill = tuple(int(a * 0.6 + b * 0.4) for a, b in zip(theme["slot"], (200, 40, 50)))

    for index, prize in enumerate(board):
        x = pad + (index % cols) * (sw + pad)
        y = header + pad + (index // cols) * (sh + pad)
        box = [x, y, x + sw, y + sh]
        face_up = index in flipped or reveal
        if not face_up:  # a face-down card
            if images.get("back"):
                try:
                    rc_paste_cover(canvas, images["back"], (x, y, x + sw, y + sh), 22)
                except Exception:
                    log.exception("Could not draw a card back")
                    draw.rounded_rectangle(box, radius=22, fill=back_fill)
                draw.rounded_rectangle(box, radius=22, outline=theme["accent"], width=4)
                badge = str(index + 1)
                badge_w = draw.textlength(badge, font=number_font)
                draw.rounded_rectangle([x + 12, y + 12, x + 12 + badge_w + 24, y + 54], radius=14, fill=(0, 0, 0, 170))
                draw.text((x + 24, y + 14), badge, font=number_font, fill=(255, 255, 255, 255))
            else:
                draw.rounded_rectangle(box, radius=22, fill=back_fill, outline=theme["accent"], width=4)
                draw.rounded_rectangle([x + 14, y + 14, x + sw - 14, y + sh - 14], radius=16, outline=theme["line"], width=2)
                mark_w = draw.textlength("?", font=mark_font)
                draw.text((x + (sw - mark_w) / 2, y + 58), "?", font=mark_font, fill=theme["line"])
                label = f"CARD {index + 1}"
                draw.text((x + (sw - draw.textlength(label, font=number_font)) / 2, y + sh - 56), label, font=number_font, fill=theme["text"])
            continue
        picked = index in flipped
        if prize is None:  # the red card
            draw.rounded_rectangle(box, radius=22, fill=(96, 18, 24), outline=(236, 54, 66), width=6 if picked else 3)
            if images.get("red"):
                try:
                    with Image.open(io.BytesIO(images["red"])) as source:
                        art = ImageOps.contain(source.convert("RGBA"), (sw - 40, sh - 100))
                    canvas.paste(art, (x + (sw - art.width) // 2, y + 24 + (sh - 100 - art.height) // 2), art)
                except Exception:
                    log.exception("Could not draw the red card")
                    draw_red_card_picture(draw, (x, y + 20, x + sw, y + sh - 60))
            else:
                draw_red_card_picture(draw, (x, y + 20, x + sw, y + sh - 60))
            label = "RED CARD"
            draw.text((x + (sw - draw.textlength(label, font=name_font)) / 2, y + sh - 44), label, font=name_font, fill=(255, 205, 205))
        else:
            outline = theme["accent"] if picked else theme["line"]
            draw.rounded_rectangle(box, radius=22, fill=theme["slot"], outline=outline, width=6 if picked else 2)
            data = images.get(prize.id)
            name = fit_text(draw, rc_prize_title(prize), name_font, sw - 24)
            if prize.reward_type == "club" and prize.club is not None:
                tier = prize.club_variant if prize.club_variant in TIER_NAME else "normal"
                on_art = tier in ART_TIERS
                if on_art:
                    art = slot_art(tier, sw + 1, sh + 1, 22, (sw - 40, sh - 100), 36 + (sh - 100) // 2, True)
                    canvas.paste(art, (x, y), art)
                    draw.rounded_rectangle(box, radius=22, outline=TIER_OUTLINE[tier] if picked else theme["line"], width=6 if picked else 2)
                if data:
                    try:
                        with Image.open(io.BytesIO(data)) as source:
                            logo = ImageOps.contain(source.convert("RGBA"), (sw - 40, sh - 100))
                        logo = apply_tier(logo, tier)
                        canvas.paste(logo, (x + (sw - logo.width) // 2, y + 36 + (sh - 100 - logo.height) // 2), logo)
                    except Exception:
                        log.exception("Could not draw a club prize")
                if on_art:
                    draw.text((x + (sw - draw.textlength(name, font=name_font)) / 2, y + sh - 44), name, font=name_font, fill=(250, 250, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0, 210))
                else:
                    draw.text((x + (sw - draw.textlength(name, font=name_font)) / 2, y + sh - 44), name, font=name_font, fill=theme["text"])
                if tier != "normal":
                    add_sparkles(draw, (x + 14, y + 40, x + sw - 14, y + sh - 60), 4, 6, 12, TIER_SPARKS[tier])
            else:
                drawn = False
                if data:
                    try:
                        with Image.open(io.BytesIO(data)) as source:
                            art = ImageOps.contain(source.convert("RGBA"), (sw - 60, sh - 110))
                        canvas.paste(art, (x + (sw - art.width) // 2, y + 28 + (sh - 100 - art.height) // 2), art)
                        drawn = True
                    except Exception:
                        log.exception("Could not draw a prize picture")
                if not drawn:
                    draw_reward_icon(canvas, (x + 20, y + 24, x + sw - 20, y + sh - 56), prize, theme)
                draw.text((x + (sw - draw.textlength(name, font=name_font)) / 2, y + sh - 44), name, font=name_font, fill=theme["text"])
        if reveal and not picked:
            draw.rounded_rectangle(box, radius=22, fill=(0, 0, 0, 125))
        badge = str(index + 1)
        badge_w = draw.textlength(badge, font=get_font(22))
        draw.rounded_rectangle([x + 10, y + 10, x + 10 + badge_w + 16, y + 36], radius=10, fill=(0, 0, 0, 150))
        draw.text((x + 18, y + 12), badge, font=get_font(22), fill=(255, 255, 255, 255))
    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


class RedCardRunView(discord.ui.View):
    """One Red Card Run: ten numbered buttons, a Cash out button, and the board drawn above them. Only the player who started it can press."""

    def __init__(self, user_id: int, mode: str, board: list, images: dict, theme: dict, cfg, free: bool = True):
        super().__init__(timeout=RC_IDLE_SECONDS)
        self.user_id = user_id
        self.mode = mode
        self.free = free  # a run from the shop or from a ticket never touches the free cooldown
        self.board = board
        self.images = images
        self.theme = theme
        self.cfg = cfg
        self.flipped: list[int] = []
        self.finished = False
        self.lock = asyncio.Lock()
        self.message = None
        self.number_buttons: list[discord.ui.Button] = []
        for index in range(RC_CARDS):
            button = discord.ui.Button(label=str(index + 1), style=discord.ButtonStyle.secondary, row=index // 5)
            button.callback = self.make_flip(index)
            self.number_buttons.append(button)
            self.add_item(button)
        self.cash_button = discord.ui.Button(label="Cash out", emoji="💰", style=discord.ButtonStyle.success, row=2, disabled=True)
        self.cash_button.callback = self.cash_pressed
        self.add_item(self.cash_button)

    # ---- what is on the board
    def won(self) -> list:
        return [self.board[i] for i in self.flipped if self.board[i] is not None]

    def reds_left(self) -> int:
        return sum(1 for i, card in enumerate(self.board) if card is None and i not in self.flipped)

    def cards_left(self) -> int:
        return RC_CARDS - len(self.flipped)

    def safe_left(self) -> int:
        return self.cards_left() - self.reds_left()

    def sync_buttons(self, over: bool = False):
        for index, button in enumerate(self.number_buttons):
            if index in self.flipped:
                button.style = discord.ButtonStyle.danger if self.board[index] is None else discord.ButtonStyle.success
            button.disabled = over or index in self.flipped
        self.cash_button.disabled = over or not self.won()
        self.cash_button.label = "Cash out"

    def make_embed(self, final: dict | None = None) -> discord.Embed:
        reds = sum(1 for card in self.board if card is None)
        title = RC_TITLES[self.mode]
        if final is None:
            pot = rc_pot_lines(self.won())
            chance = round(self.reds_left() / max(1, self.cards_left()) * 100)
            text = (
                f"**{reds}** of the {RC_CARDS} cards {'is' if reds == 1 else 'are'} a 🟥 red card. Turn cards over with the numbered buttons. "
                "A red card ends the run and you **lose everything** you won in it. Press **Cash out** to keep it.\n\n"
                + ("**Won so far:**\n" + "\n".join(pot) if pot else "Nothing won yet - turn a card over!")
                + f"\n\n🎲 Chance the next card is red: **{chance}%** ({self.reds_left()} red in {self.cards_left()} cards left)"
            )
            embed = discord.Embed(title=f"🟥 {title}", description=text, color=ORANGE)
            embed.set_footer(text=f"Only the player who started the run can press the buttons. A run nobody touches for {RC_IDLE_SECONDS // 60} minutes is cashed out for you.")
        else:
            embed = discord.Embed(title=final["title"], description=final["text"], color=final["color"])
            embed.set_footer(text=final.get("footer") or "")
        embed.set_image(url="attachment://redcard.png")
        return embed

    async def render(self, final: dict | None = None):
        status = final["status"] if final else "Pick a card"
        png = await asyncio.to_thread(
            build_redcard_image, self.board, self.flipped, self.theme, self.images, self.mode, status, bool(final)
        )
        return self.make_embed(final), discord.File(io.BytesIO(png), filename="redcard.png")

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(f"This isn't your run. Start your own with /{REDCARD_GROUP} run!", ephemeral=True)
            return False
        return True

    # ---- playing
    def make_flip(self, index: int):
        async def flip(interaction: discord.Interaction):
            await self.flip_card(interaction, index)

        return flip

    async def flip_card(self, interaction: discord.Interaction, index: int):
        async with self.lock:
            if self.finished or index in self.flipped:
                await interaction.response.defer()
                return
            self.flipped.append(index)
            if self.board[index] is None:
                await self.finish(interaction, "lost")
            elif self.safe_left() == 0:
                await self.finish(interaction, "cleared")
            else:
                self.sync_buttons()
                await interaction.response.defer()
                embed, file = await self.render()
                await interaction.edit_original_response(embed=embed, attachments=[file], view=self)

    async def cash_pressed(self, interaction: discord.Interaction):
        async with self.lock:
            if self.finished or not self.won():
                await interaction.response.defer()
                return
            await self.finish(interaction, "cashed")

    async def finish(self, interaction, how: str):
        """End the run. how: lost, cashed, cleared or auto (nobody pressed anything for a while). The caller holds the lock."""
        self.finished = True
        self.stop()
        won = self.won()
        self.sync_buttons(over=True)
        results = []
        if interaction is not None and not interaction.response.is_done():
            await interaction.response.defer()  # the prizes and the picture can take a moment
        if how == "lost":
            lost = rc_pot_lines(won)
            text = "You turned over the 🟥 **red card**!\n" + (
                "You lose everything this run won:\n" + "\n".join(lost) if lost else "You hadn't won anything yet, so there's nothing to lose."
            )
            final = {"title": f"🟥 {RC_TITLES[self.mode]} - red card!", "text": text, "color": RED, "status": "Red card!"}
        else:
            results = await rc_give_prizes(self.user_id, won) if won else []
            lines = rc_result_lines(results)
            intro = {"cleared": "🏆 You turned over every safe card!", "auto": "⌛ Nobody pressed anything for a while, so the run was cashed out for you.", "cashed": "💰 You cashed out!"}[how]
            text = intro + ("\n\n**You won:**\n" + "\n".join(lines) if lines else "\n\nYou hadn't won anything.")
            leftover = self.cards_left() - self.reds_left()
            final = {"title": f"🟩 {RC_TITLES[self.mode]} - cashed out", "text": text, "color": GREEN, "status": "Cashed out",
                     "footer": f"{len(won)} prize{'s' if len(won) != 1 else ''} won" + (f" - {leftover} safe card{'s' if leftover != 1 else ''} left behind" if leftover > 0 else "")}
        RC_ACTIVE.discard(self.user_id)
        if self.free:
            await rc_end_cooldown(self.user_id, self.mode)
        try:
            embed, file = await self.render(final)
            if interaction is not None:
                await interaction.edit_original_response(embed=embed, attachments=[file], view=self)
            elif self.message is not None:
                await self.message.edit(embed=embed, attachments=[file], view=self)
        except Exception:
            log.warning("Could not show the end of a Red Card Run", exc_info=True)
        if how != "lost" and won:
            xp = sum(int(result.get("xp", 0) or 0) for _prize, result in results)
            event = {"kind": "redcard", "extreme": self.mode == "extreme", "prizes": len(won)}
            if xp:
                event["xp"] = xp
            await fire_quest(self.user_id, event, interaction)

    async def on_timeout(self):
        async with self.lock:
            if self.finished:
                return
            if self.won():
                await self.finish(None, "auto")
                return
            self.finished = True
            RC_ACTIVE.discard(self.user_id)
            if self.free:
                await rc_end_cooldown(self.user_id, self.mode)
            self.sync_buttons(over=True)
            try:
                final = {"title": f"🟥 {RC_TITLES[self.mode]} - ended", "text": "You didn't turn over any card, so the run ended with nothing won.", "color": ORANGE, "status": "Run ended"}
                embed, file = await self.render(final)
                if self.message is not None:
                    await self.message.edit(embed=embed, attachments=[file], view=self)
            except Exception:
                log.warning("Could not show the end of an idle Red Card Run", exc_info=True)


RC_BUYS_KEY = "catchcoins_rc_buys"  # per player: {"day": UK date, "normal": runs bought that day, "extreme": ...}
RC_SHOP_LIMITS = {"normal": 5, "extreme": 1}  # most Red Card Runs a player can buy from /club shop per UK day
RC_SHOP_KEYS = {"normal": "redcard_run", "extreme": "redcard_extreme"}  # the shop items
RC_TICKET_KEYS = {"normal": "rc_ticket", "extreme": "rc_extreme_ticket"}  # the stored tickets


def pack_buys_today(extra_data, key: str = "energy_pack") -> int:
    """Energy packs (the small or the big one) a player bought today (UK time)."""
    raw = (extra_data or {}).get(PACK_SPECS[key][2])
    if isinstance(raw, dict) and raw.get("day") == uk_today():
        try:
            return max(0, int(raw.get("n", 0) or 0))
        except (TypeError, ValueError):
            return 0
    return 0


def pack_buys_left(extra_data, key: str = "energy_pack") -> int:
    return max(0, shop_limit(key, PACK_SPECS[key][1]) - pack_buys_today(extra_data, key))


def rc_shop_limit(mode: str) -> int:
    return shop_limit(RC_SHOP_KEYS[mode], RC_SHOP_LIMITS[mode])


def rc_buys_today(extra_data, mode: str) -> int:
    raw = (extra_data or {}).get(RC_BUYS_KEY)
    if isinstance(raw, dict) and raw.get("day") == uk_today():
        try:
            return max(0, int(raw.get(mode, 0) or 0))
        except (TypeError, ValueError):
            return 0
    return 0


def rc_buys_left(extra_data, mode: str) -> int:
    return max(0, rc_shop_limit(mode) - rc_buys_today(extra_data, mode))


def rc_set_buys(player: Player, mode: str, change: int):
    """Add (or take back) one bought run in today's count. The caller saves."""
    today = uk_today()
    raw = (player.extra_data or {}).get(RC_BUYS_KEY)
    record = dict(raw) if isinstance(raw, dict) and raw.get("day") == today else {"day": today}
    record[mode] = max(0, int(record.get(mode, 0) or 0) + change)
    player.extra_data = {**(player.extra_data or {}), RC_BUYS_KEY: record}


async def rc_check(user_id: int, mode: str):
    """Everything that has to be true before a run can start (nothing is charged and no cooldown is used here).

    Returns (error text or None, settings, prizes). On success the player is marked as having a run open (RC_ACTIVE):
    the caller must then start the run with rc_launch, or call RC_ACTIVE.discard(user_id).
    """
    try:
        cfg = await load_redcard_settings()
    except Exception:
        log.exception("Could not load the Red Card Run settings")
        return "Something went wrong. Try again in a moment.", None, []
    if not cfg.enabled:
        return "Red Card Run is switched off right now.", cfg, []
    if user_id in RC_ACTIVE:
        return "You already have a Red Card Run going - finish it first!", cfg, []
    prizes = await load_redcard_prizes(mode)
    if not prizes:
        return "This run has no prizes yet. An admin needs to add some in the admin panel (Red card prizes).", cfg, []
    RC_ACTIVE.add(user_id)
    return None, cfg, prizes


class RunTicketView(discord.ui.View):
    """Under the "your next run is ready at ..." message: use a Red Card Run Ticket instead of waiting."""

    def __init__(self, user_id: int, mode: str, have: int, offer: tuple | None = None):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.mode = mode
        self.offer = offer  # (price, runs left to buy today) when a run can be bought right here
        if have > 0:
            button = discord.ui.Button(label=f"Use a ticket ({have})", emoji="🎟️", style=discord.ButtonStyle.success)
            button.callback = self.pressed
            self.add_item(button)
        if offer is not None:
            price, left = offer
            label = f"Buy a run - {price} {settings.currency_name} ({left} left today)"
            buy = discord.ui.Button(label=label[:80], emoji="🟥" if mode == "normal" else "🔥", style=discord.ButtonStyle.primary)
            buy.callback = self.buy_pressed
            self.add_item(buy)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your run. Start your own with /redcard run!", ephemeral=True)
            return False
        return True

    async def pressed(self, interaction: discord.Interaction):
        self.stop()
        ok = await use_run_ticket(interaction, self.mode)
        if ok:
            try:
                await interaction.edit_original_response(content="🎟️ Ticket used - your run has started below!", view=None)
            except discord.HTTPException:
                pass


    async def buy_pressed(self, interaction: discord.Interaction):
        price, left = self.offer
        view = RunBuyConfirmView(self.user_id, self.mode, price)
        await interaction.response.send_message(
            f"Pay **{price} {settings.currency_name}** for an extra {'EXTREME ' if self.mode == 'extreme' else ''}Red Card Run? It starts right away ({left} left to buy today).",
            view=view, ephemeral=True,
        )


class RunBuyConfirmView(discord.ui.View):
    """The "are you sure" step before a run is bought inside /redcard run."""

    def __init__(self, user_id: int, mode: str, price: int):
        super().__init__(timeout=60)
        self.user_id, self.mode, self.price = user_id, mode, price
        yes = discord.ui.Button(label=f"Yes, pay {price}", emoji="✅", style=discord.ButtonStyle.success)
        yes.callback = self.confirm
        no = discord.ui.Button(label="Cancel", style=discord.ButtonStyle.secondary)
        no.callback = self.cancel
        self.add_item(yes)
        self.add_item(no)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your run.", ephemeral=True)
            return False
        return True

    async def cancel(self, interaction: discord.Interaction):
        self.stop()
        await interaction.response.edit_message(content="Cancelled. Nothing was charged.", view=None)

    async def confirm(self, interaction: discord.Interaction):
        self.stop()
        await interaction.response.edit_message(content="Starting your run...", view=None)
        await buy_run_here(interaction, self.mode)


async def buy_run_here(interaction: discord.Interaction, mode: str) -> bool:
    """Buy and start a Red Card Run inside /redcard run (same price and daily limit as the shop, and counted together with it)."""
    user_id = interaction.user.id
    try:
        catalog = await load_shop_catalog()
    except Exception:
        log.exception("Could not read the shop for a Red Card Run")
        catalog = {}
    item = catalog.get(RC_SHOP_KEYS[mode])
    if item is None:
        await rc_say(interaction, "Extra runs aren't for sale right now.")
        return False
    cost = int(item["price"])
    error, cfg, prizes = await rc_check(user_id, mode)  # nothing is charged if the run can't start
    if error:
        await rc_say(interaction, error)
        return False
    async with user_lock(user_id):
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        if rc_buys_left(player.extra_data, mode) <= 0:
            error = f"You've already bought {rc_shop_limit(mode)} of these today. It resets at midnight UK time."
        else:
            try:
                await player.remove_money(cost)
            except ValueError:
                error = f"That costs {cost} {settings.currency_name}, and you have {player.money}."
            else:
                try:
                    rc_set_buys(player, mode, 1)
                    await player.asave(update_fields=["extra_data"])
                except Exception:
                    log.exception("Could not count a bought Red Card Run")
                    await player.add_money(cost)
                    error = "Something went wrong, so you were refunded."
    if error:
        RC_ACTIVE.discard(user_id)
        await rc_say(interaction, error)
        return False
    ok = await rc_launch(
        interaction, mode, cfg, prizes, free=False, tell=False,
        intro=f"🟥 {interaction.user.mention} bought a **{item['name']}** for {cost} {settings.currency_name}!",
    )
    if not ok:  # give the money and the daily try back
        async with user_lock(user_id):
            player, _ = await Player.objects.aget_or_create(discord_id=user_id)
            await player.add_money(cost)
            rc_set_buys(player, mode, -1)
            await player.asave(update_fields=["extra_data"])
        await rc_say(interaction, "Something went wrong starting your run, so you were refunded.")
        return False
    await fire_quest(user_id, {"kind": "shop_spend", "amount": cost}, interaction)
    return True


async def use_run_ticket(interaction: discord.Interaction, mode: str, before_start=None) -> bool:
    """Use a stored Red Card Run Ticket (normal or extreme): the run starts now and the cooldown is left alone.

    `before_start` is an optional async function that answers the interaction with the new inventory (the inventory page);
    without it the run answers the interaction itself. Returns True when the run started.
    """
    user_id = interaction.user.id
    key = RC_TICKET_KEYS[mode]
    error, cfg, prizes = await rc_check(user_id, mode)
    if error:
        await interaction.response.send_message(error, ephemeral=True)
        return False
    _player, found = await take_stored_item(user_id, key)
    if not found:
        RC_ACTIVE.discard(user_id)
        await interaction.response.send_message(f"You don't have a {SHOP_ITEMS[key]['name']}.", ephemeral=True)
        return False
    if before_start is not None:
        await before_start()
    ok = await rc_launch(
        interaction, mode, cfg, prizes, free=False, tell=False,
        intro=f"🎟️ {interaction.user.mention} used a **{SHOP_ITEMS[key]['name']}**!",
    )
    if not ok:
        await return_stored_item(user_id, key)
        text = "Something went wrong starting your run, so your ticket is back in your inventory."
        try:
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        except Exception:
            log.warning("Could not tell the player a ticket run failed", exc_info=True)
    return ok


async def rc_say(interaction: discord.Interaction, text: str, view=None):
    """Reply to the player privately, whether or not the interaction was already answered (the menu's buttons defer first)."""
    kwargs = {"view": view} if view is not None else {}
    if interaction.response.is_done():
        await interaction.followup.send(text, ephemeral=True, **kwargs)
    else:
        await interaction.response.send_message(text, ephemeral=True, **kwargs)


async def rc_cooldown_reply(interaction: discord.Interaction, mode: str, error: str):
    """The 'not ready yet' message, with a button to use a ticket if the player has one."""
    view = None
    try:
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        have = get_inventory(player.extra_data).get(RC_TICKET_KEYS[mode], 0)
        offer = None
        if settings.currency_name:
            item = (await load_shop_catalog()).get(RC_SHOP_KEYS[mode])
            left = rc_buys_left(player.extra_data, mode)
            if item is not None and left > 0:
                offer = (int(item["price"]), left)
        if have > 0 or offer is not None:
            view = RunTicketView(interaction.user.id, mode, have, offer)
    except Exception:
        log.warning("Could not look for Red Card Run tickets", exc_info=True)
    await rc_say(interaction, error, view)


async def rc_launch(interaction: discord.Interaction, mode: str, cfg, prizes: list, free: bool = True, intro: str | None = None, tell: bool = True) -> bool:
    """Deal the board and post the run (RC_ACTIVE was set by rc_check). Returns True when it started.

    free: a normal /redcard run that uses the cooldown (or the extreme daily limit). A bought run or a ticket run is not free: it
    leaves both alone. On failure the run is released again; the player is told only when `tell` is on.
    """
    user_id = interaction.user.id
    started = False
    before: dict = {}
    try:
        if free:
            error, before = await rc_begin(user_id, mode, cfg)
            if error:
                RC_ACTIVE.discard(user_id)
                await rc_cooldown_reply(interaction, mode, error)
                return False
            started = True
        if not interaction.response.is_done():
            await interaction.response.defer()
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        board = await deal_redcard_board(prizes, rc_red_count(cfg, mode))
        images = await asyncio.to_thread(rc_read_images, board, cfg, mode)
        view = RedCardRunView(user_id, mode, board, images, get_theme(player.extra_data), cfg, free=free)
        embed, file = await view.render()
        view.message = await interaction.followup.send(content=intro, embed=embed, file=file, view=view, wait=True)
    except Exception:
        log.exception("Could not start a Red Card Run")
        RC_ACTIVE.discard(user_id)
        if started:
            try:
                await rc_set_state(user_id, before)
            except Exception:
                log.exception("Could not undo a Red Card Run that failed to start")
        if tell:
            try:
                if interaction.response.is_done():
                    await interaction.followup.send("Something went wrong starting your run, so it didn't count. Try again!", ephemeral=True)
                else:
                    await interaction.response.send_message("Something went wrong starting your run, so it didn't count. Try again!", ephemeral=True)
            except Exception:
                log.warning("Could not tell the player a Red Card Run failed", exc_info=True)
        return False
    await fire_quest(user_id, {"kind": "redcard_play", "extreme": mode == "extreme"}, interaction)
    return True


async def start_redcard(interaction: discord.Interaction, mode: str):
    """Start a normal or an extreme run from the /redcard run menu."""
    error, cfg, prizes = await rc_check(interaction.user.id, mode)
    if error:
        await rc_say(interaction, error)
        return
    await rc_launch(interaction, mode, cfg, prizes, free=True)


async def rc_menu_status(user_id: int) -> dict:
    """What the /redcard run menu shows for each mode: {mode: (can start now, text)}. Nothing is started or charged here."""
    status = {"normal": (True, "Ready"), "extreme": (True, "Ready")}
    try:
        cfg = await load_redcard_settings()
        if not cfg.enabled:
            return {mode: (False, "Switched off right now") for mode in status}
        player, _ = await Player.objects.aget_or_create(discord_id=user_id)
        state = rc_state(player.extra_data)
        inventory = get_inventory(player.extra_data)
        now = timezone.now()
        last = scout_time(state.get("last_normal"))
        wait = timedelta(minutes=max(0, int(cfg.normal_cooldown_minutes or 0)))
        if last is not None and last + wait > now:
            status["normal"] = (False, f"Ready <t:{int((last + wait).timestamp())}:R>")
        today = uk_today()
        used = int(state.get("extreme_used", 0) or 0) if state.get("extreme_day") == today else 0
        limit = max(1, int(cfg.extreme_daily_limit or 1))
        if used >= limit:
            status["extreme"] = (False, f"Used today, back <t:{int(lottery_reset().timestamp())}:R>")
        for mode in status:
            have = inventory.get(RC_TICKET_KEYS[mode], 0)
            if have and not status[mode][0]:
                status[mode] = (False, status[mode][1] + f" · 🎟️ {have} ticket{'s' if have != 1 else ''}")
    except Exception:
        log.warning("Could not read the Red Card Run status", exc_info=True)
    return status


class RedCardPickView(discord.ui.View):
    """/redcard run: choose a normal or an extreme run."""

    def __init__(self, user_id: int, status: dict):
        super().__init__(timeout=120)
        self.user_id = user_id
        self.message = None
        for mode, label, emoji, style in (("normal", "Normal run", "🟥", discord.ButtonStyle.primary), ("extreme", "Extreme run", "🔥", discord.ButtonStyle.danger)):
            button = discord.ui.Button(label=label, emoji=emoji, style=style)
            button.callback = self.make_callback(mode)
            self.add_item(button)

    def make_callback(self, mode: str):
        async def pressed(interaction: discord.Interaction):
            self.stop()
            await interaction.response.defer()
            try:
                await interaction.edit_original_response(content="Starting your run...", embed=None, view=None)
            except discord.HTTPException:
                pass
            await start_redcard(interaction, mode)
        return pressed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(f"This isn't your menu. Use /{REDCARD_GROUP} run to start your own!", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


def rc_menu_embed(status: dict) -> discord.Embed:
    embed = discord.Embed(
        title="Red Card Run",
        description="Turn over cards for prizes. A red card loses it all, so cash out in time!\nChoose a run:",
        color=RED,
    )
    embed.add_field(name="🟥 Normal run", value=status["normal"][1], inline=True)
    embed.add_field(name="🔥 Extreme run", value=status["extreme"][1] + "\nMany more red cards, much better prizes. Once a day.", inline=True)
    return embed


# ---------------------------------------------------------------------------
# /clubtrade: a trade window for clubs of one version: up to 10 clubs each side, both players can edit it, both must confirm
# ---------------------------------------------------------------------------

TRADE_WINDOW_SECONDS = 300  # how long a trade window waits when nobody does anything (every change starts it again)
TRADE_MAX_SIDE = 10  # clubs (copies) each player can put in one trade
TRADE_TYPES = (("Normal", "normal"), ("Shiny", "shiny"), ("Prismatic", "prismatic"), ("Cosmic", "cosmic"), ("Eclipse", "eclipse"), ("Supernova", "supernova"))
TRADE_EMOJI = {"normal": "⚪", **TIER_EMOJI}
TRADE_SESSIONS: dict = {}  # player id -> the trade window that player started (a new one replaces it)


def trade_label(club, tier: str) -> str:
    """For example: (⭐) **Juventus** 💎 Shiny. The version is always written out."""
    marks = (f"{LEGACY_MARK} " if club.is_legacy else "") + (f"{SECRET_MARK} " if club.is_secret else "")
    return f"{marks}**{club.name}** {TRADE_EMOJI[tier]} {tier_label(tier)}"


async def trade_check(user_id: int, club_id: int, tier: str):
    """Can this player give one copy of this version in a trade right now? Returns (problem code or None, ownership row or None).
    Codes: "missing" (no such copy), "single" (needs 2 or more copies of the club in total), "listed" (every copy of the version is in an auction)."""
    if tier not in AUCTION_TIERS:
        return "missing", None
    player = await Player.objects.filter(discord_id=user_id).afirst()
    row = None
    if player is not None:
        row = await ClubOwnership.objects.filter(player=player, club_id=club_id, club__enabled=True).select_related("club").afirst()
    if row is None or copies_of(row, tier) < 1:
        return "missing", row
    listed = await listed_copies(player, club_id)
    if row.count - sum(listed.values()) < 2:
        return "single", row
    if copies_of(row, tier) - listed.get((club_id, tier), 0) < 1:
        return "listed", row
    return None, row


def trade_problem(code: str, club, tier: str, user_id: int, you: bool) -> str:
    who = "You" if you else f"<@{user_id}>"
    name = trade_label(club, tier) if club is not None else "that club"
    plain = f"**{club.name}**" if club is not None else "that club"
    if code == "single":
        return f"{who} {'need' if you else 'needs'} 2 or more copies of {plain} to trade one (a copy in a running auction doesn't count)."
    if code == "listed":
        return f"Every {tier_label(tier)} copy of {plain} that {who} {'have' if you else 'has'} is in a running auction."
    return f"{who} {'do not have' if you else 'does not have'} {name} (any more)."


async def trade_choices(user_id: int, tier: str, current: str):
    """The clubs a player can give in a trade of this version, the ones with the most copies of that version first (then A to Z)."""
    if tier not in AUCTION_TIERS:
        return []
    player = await Player.objects.filter(discord_id=user_id).afirst()
    if player is None:
        return []
    rows = ClubOwnership.objects.filter(player=player, club__enabled=True, count__gte=2)  # you need 2 copies in total
    if tier == "normal":
        rows = rows.filter(count__gt=F("shiny_count") + F("prismatic_count") + F("cosmic_count") + F("eclipse_count") + F("supernova_count") + F("darkvoid_count"))
    else:
        rows = rows.filter(**{TIER_FIELD[tier] + "__gt": 0})
    if current:
        rows = rows.filter(club__name__icontains=current)
    listed = await listed_copies(player)
    choices = []
    ordered = [row async for row in rows.select_related("club").order_by("club__name")]
    ordered.sort(key=lambda row: -copies_of(row, tier))  # stable, so the same number of copies stays A to Z
    for row in ordered:
        if row.count - sum(n for (cid, _t), n in listed.items() if cid == row.club_id) < 2:
            continue  # copies already in an auction don't count
        if copies_of(row, tier) - listed.get((row.club_id, tier), 0) < 1:
            continue
        mark = (f"{LEGACY_MARK.strip('()')} " if row.club.is_legacy else "") + (f"{SECRET_MARK.strip('()')} " if row.club.is_secret else "")
        choices.append(app_commands.Choice(name=f"{mark}{row.club.name} {TRADE_EMOJI[tier]} · x{row.count}"[:100], value=str(row.club_id)))
        if len(choices) >= 25:
            break
    return choices


async def trade_token_loss(user_id: int, club_id: int, tier: str, row=None, qty: int = 1) -> bool:
    """Would giving away `qty` copies of this version cost this player an HP Token (it is on the last copy of that version)?"""
    try:
        if row is None:
            player = await Player.objects.filter(discord_id=user_id).afirst()
            row = await ClubOwnership.objects.filter(player=player, club_id=club_id).afirst() if player else None
        if row is None or copies_of(row, tier) != qty:
            return False
        _player, derby = await load_sibling("derby").load_derby(user_id)
        return f"{club_id}:{tier}" in derby["hp_boost"]
    except Exception:
        log.exception("Could not check the HP Token of a trade")
        return False


async def drop_lost_token(user_id: int, club_id: int, tier: str):
    """After a trade: an HP Token on a version the player no longer has is gone."""
    try:
        player = await Player.objects.filter(discord_id=user_id).afirst()
        row = await ClubOwnership.objects.filter(player=player, club_id=club_id).afirst() if player else None
        if row is not None and copies_of(row, tier) > 0:
            return
        key = f"{club_id}:{tier}"

        def drop(d, p, extra):
            if key in d["hp_boost"]:
                d["hp_boost"].remove(key)
                return True
            return False

        await load_sibling("derby").derby_edit(user_id, drop)
    except Exception:
        log.exception("Could not remove the HP Token after a trade")


async def trade_offerable(user_id: int, tier: str, search: str = "") -> list:
    """[(ownership row, most copies the player can give of this version right now)], the clubs with the most copies of that version first (then A to Z).
    A player always keeps at least 1 copy of a club (any version), and copies up in a running auction don't count."""
    if tier not in AUCTION_TIERS:
        return []
    player = await Player.objects.filter(discord_id=user_id).afirst()
    if player is None:
        return []
    rows = ClubOwnership.objects.filter(player=player, club__enabled=True, count__gte=2)
    if tier == "normal":
        rows = rows.filter(count__gt=F("shiny_count") + F("prismatic_count") + F("cosmic_count") + F("eclipse_count") + F("supernova_count") + F("darkvoid_count"))
    else:
        rows = rows.filter(**{TIER_FIELD[tier] + "__gt": 0})
    if search:
        rows = rows.filter(club__name__icontains=search)
    listed = await listed_copies(player)
    out = []
    ordered = [row async for row in rows.select_related("club").order_by("club__name")]
    ordered.sort(key=lambda row: -copies_of(row, tier))  # stable, so the same number of copies stays A to Z
    for row in ordered:
        in_auction = sum(n for (cid, _t), n in listed.items() if cid == row.club_id)
        most = min(copies_of(row, tier) - listed.get((row.club_id, tier), 0), row.count - in_auction - 1)
        if most >= 1:
            out.append((row, most))
    return out


def trade_lines(side: dict, clubs: dict) -> str:
    """The clubs on one side of a trade, one per line."""
    if not side:
        return "*nothing yet*"
    lines = []
    for club_id, qty in sorted(side.items(), key=lambda kv: clubs[kv[0]].name.lower()):
        club = clubs[club_id]
        mark = (f"{LEGACY_MARK} " if club.is_legacy else "") + (f"{SECRET_MARK} " if club.is_secret else "")
        lines.append(f"• {mark}**{club.name}**" + (f" ×{qty}" if qty > 1 else ""))
    return "\n".join(lines)


async def perform_trade_multi(a_id: int, b_id: int, tier: str, a_gives: dict, b_gives: dict):
    """Swap the copies: a_gives / b_gives are {club id: copies}. Returns (error text or None, {club id: Club}).
    Everything is checked again while both players are locked, and nothing changes unless every copy is still there."""
    first, second = sorted((a_id, b_id))
    async with AUCTION_LOCK:
        async with user_lock(first):
            async with user_lock(second):
                clubs: dict = {}
                for user_id, gives in ((a_id, a_gives), (b_id, b_gives)):
                    offer = {row.club_id: (row, most) for row, most in await trade_offerable(user_id, tier)}
                    for club_id, qty in gives.items():
                        if club_id not in offer or offer[club_id][1] < qty:
                            name = offer[club_id][0].club.name if club_id in offer else None
                            if name is None:
                                club = await Club.objects.filter(pk=club_id).afirst()
                                name = club.name if club else "a club"
                            return f"<@{user_id}> can't give {qty} × {name} {TRADE_EMOJI[tier]} any more (they need to keep 1 copy of every club, and copies in an auction don't count).", {}
                        clubs[club_id] = offer[club_id][0].club
                players = {}
                for user_id in (a_id, b_id):
                    players[user_id], _ = await Player.objects.aget_or_create(discord_id=user_id)
                    try:
                        await keep_unlocked_frames(players[user_id])  # frames you earn by owning clubs stay yours
                    except Exception:
                        log.exception("Could not keep the frames before a trade")
                taken: list = []
                failed = False
                for user_id, gives in ((a_id, a_gives), (b_id, b_gives)):
                    for club_id, qty in gives.items():
                        for _ in range(qty):
                            if await take_copy(players[user_id], club_id, tier):
                                taken.append((user_id, club_id))
                            else:
                                failed = True
                                break
                        if failed:
                            break
                    if failed:
                        break
                if failed:
                    for user_id, club_id in taken:  # put the copies back
                        await record_find(players[user_id], clubs[club_id], tier, track=False)
                    return "A copy isn't there any more, so nothing was traded.", {}
                for user_id, club_id in taken:
                    receiver = b_id if user_id == a_id else a_id
                    await record_find(players[receiver], clubs[club_id], tier, source="trade")
    for user_id, gives in ((a_id, a_gives), (b_id, b_gives)):
        for club_id in gives:
            await drop_lost_token(user_id, club_id, tier)
    return None, clubs


class TradeSession:
    """One open trade: both sides, who confirmed, and the message everybody looks at. Any edit clears the confirmations."""

    def __init__(self, a_id: int, b_id: int, a_name: str, b_name: str, tier: str):
        self.a, self.b = a_id, b_id
        self.names = {a_id: a_name, b_id: b_name}
        self.tier = tier
        self.sides: dict = {a_id: {}, b_id: {}}  # player id -> {club id: copies}
        self.clubs: dict = {}  # club id -> Club (for the names)
        self.confirmed: set = set()
        self.rev = 0  # goes up on every edit, so an old "are you sure?" can't confirm a changed trade
        self.note = ""
        self.message = None
        self.view = None
        self.done = False
        self.final_embed = None
        self.lock = asyncio.Lock()

    def other(self, user_id: int) -> int:
        return self.b if user_id == self.a else self.a

    def count(self, user_id: int) -> int:
        return sum(self.sides[user_id].values())

    def touch(self, note: str):
        self.rev += 1
        self.confirmed.clear()
        self.note = note

    def embed(self, extra: str = "") -> discord.Embed:
        lines = [f"Every club here is {TRADE_EMOJI[self.tier]} **{tier_label(self.tier)}**. Up to {TRADE_MAX_SIDE} clubs each side, and the sides can be different sizes."]
        if extra:
            lines += ["", extra]
        embed = discord.Embed(title="🔁 Trade", description="\n".join(lines), color=GOLD)
        for user_id in (self.a, self.b):
            tick = "✅ confirmed" if user_id in self.confirmed else "⬜ not confirmed"
            embed.add_field(name=f"{self.names[user_id]} gives ({self.count(user_id)}/{TRADE_MAX_SIDE}) · {tick}", value=trade_lines(self.sides[user_id], self.clubs)[:1000], inline=True)
        if self.note:
            embed.add_field(name="Last change", value=self.note[:200], inline=False)
        embed.set_footer(text=f"Each of you edits only your own side. Any change clears the confirmations. Both of you must confirm. Ends after {TRADE_WINDOW_SECONDS // 60} quiet minutes.")
        return embed

    async def warnings(self) -> str:
        out = []
        for user_id in (self.a, self.b):
            for club_id, qty in self.sides[user_id].items():
                if await trade_token_loss(user_id, club_id, self.tier, None, qty):
                    out.append(f"⚠️ {self.names[user_id]} would lose the HP Token on **{self.clubs[club_id].name}** (their last {tier_label(self.tier)} copy).")
        return "\n".join(out)

    def new_view(self) -> "TradeWindowView":
        if self.view is not None:
            self.view.stop()
        self.view = TradeWindowView(self)
        return self.view

    async def payload(self) -> dict:
        warn = await self.warnings()
        return {"embed": self.embed(warn), "view": self.new_view(), "allowed_mentions": discord.AllowedMentions.none()}

    async def refresh(self):
        """Redraw the public message after an edit (it does not answer an interaction)."""
        if self.message is None or self.done:
            return
        try:
            await self.message.edit(**await self.payload())
        except discord.HTTPException:
            log.warning("Could not update a trade message", exc_info=True)

    async def end(self, text: str):
        self.done = True
        for user_id in (self.a, self.b):
            if TRADE_SESSIONS.get(user_id) is self:
                del TRADE_SESSIONS[user_id]
        if self.view is not None:
            self.view.stop()
        if self.message is not None:
            try:
                await self.message.edit(content=text, embed=self.embed(), view=None, allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass

    async def execute(self) -> str | None:
        """Both confirmed: swap everything. Returns an error text, or None when the trade went through (the message is then updated)."""
        error, clubs = await perform_trade_multi(self.a, self.b, self.tier, dict(self.sides[self.a]), dict(self.sides[self.b]))
        if error:
            self.confirmed.clear()
            self.rev += 1
            self.note = "The trade didn't happen. " + error
            return error
        self.done = True
        for user_id in (self.a, self.b):
            if TRADE_SESSIONS.get(user_id) is self:
                del TRADE_SESSIONS[user_id]
        if self.view is not None:
            self.view.stop()
        embed = discord.Embed(title="🔁 Trade complete!", color=discord.Color.green())
        embed.description = f"All clubs were {TRADE_EMOJI[self.tier]} **{tier_label(self.tier)}**."
        for user_id in (self.a, self.b):
            embed.add_field(name=f"{self.names[user_id]} gave ({self.count(user_id)})", value=trade_lines(self.sides[user_id], self.clubs)[:1000], inline=True)
        self.final_embed = embed
        return None


class TradeWindowView(discord.ui.View):
    """The buttons under the trade message. Only the two players can use them."""

    def __init__(self, session: TradeSession):
        super().__init__(timeout=TRADE_WINDOW_SECONDS)
        self.s = session

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id not in (self.s.a, self.s.b):
            await interaction.response.send_message("This trade is between two other players.", ephemeral=True)
            return False
        if self.s.done:
            await interaction.response.send_message("This trade is over.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        if self.s.view is self and not self.s.done:
            await self.s.end("⌛ This trade ran out of time.")

    async def open_editor(self, interaction: discord.Interaction, owner_id: int):
        view = TradeEditView(self.s, interaction.user.id, owner_id)
        await interaction.response.send_message(**await view.payload(), ephemeral=True)

    @discord.ui.button(label="Edit my side", emoji="✏️", style=discord.ButtonStyle.primary, row=0)
    async def edit_mine(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.open_editor(interaction, interaction.user.id)

    @discord.ui.button(label="Confirm", emoji="✅", style=discord.ButtonStyle.success, row=1)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        s = self.s
        async with s.lock:
            if s.done:
                await interaction.response.send_message("This trade is over.", ephemeral=True)
                return
            me = interaction.user.id
            if me in s.confirmed:  # pressing it again takes the confirmation back
                s.confirmed.discard(me)
                s.note = f"{s.names[me]} took their confirmation back."
                await interaction.response.edit_message(**await s.payload())
                return
            if not s.sides[s.a] and not s.sides[s.b]:  # one side may be empty (a free gift), but not both
                await interaction.response.send_message("Add at least 1 club to the trade.", ephemeral=True)
                return
            if s.count(me) > s.count(s.other(me)):  # you give more clubs than you get: a second, private check
                view = TradeSureView(s, me, s.rev)
                await interaction.response.send_message(
                    f"⚠️ You give **{s.count(me)}** club{'s' if s.count(me) != 1 else ''} and get **{s.count(s.other(me))}**.\n\n**You give:**\n{trade_lines(s.sides[me], s.clubs)}\n\n**You get:**\n{trade_lines(s.sides[s.other(me)], s.clubs)}\n\nAre you sure?",
                    view=view, ephemeral=True,
                )
                return
            s.confirmed.add(me)
            await finish_confirm(s, interaction)

    @discord.ui.button(label="Cancel trade", emoji="✖️", style=discord.ButtonStyle.danger, row=1)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        async with self.s.lock:
            await interaction.response.defer()
            await self.s.end(f"✖️ {interaction.user.display_name} cancelled the trade.")


async def finish_confirm(s: TradeSession, interaction: discord.Interaction, edit_ephemeral: str | None = None):
    """A confirmation was added (the session lock is held): run the trade if both have confirmed, else redraw the message."""
    if len(s.confirmed) == 2:
        error = await s.execute()
        if error is None:
            if edit_ephemeral is not None:
                await interaction.response.edit_message(content=edit_ephemeral, view=None)
            else:
                await interaction.response.defer()
            if s.message is not None:
                try:
                    await s.message.edit(content=None, embed=s.final_embed, view=None, allowed_mentions=discord.AllowedMentions.none())
                except discord.HTTPException:
                    log.warning("Could not post a trade result", exc_info=True)
            return
    if edit_ephemeral is not None:
        await interaction.response.edit_message(content="✅ Confirmed. Waiting for the other player." if len(s.confirmed) < 2 else f"❌ {s.note}", view=None)
        await s.refresh()
    else:
        await interaction.response.edit_message(**await s.payload())


class TradeSureView(discord.ui.View):
    """The private "are you sure?" for the player who gives more clubs than they get."""

    def __init__(self, session: TradeSession, user_id: int, rev: int):
        super().__init__(timeout=120)
        self.s, self.user_id, self.rev = session, user_id, rev

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your trade message.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Yes, confirm", emoji="✅", style=discord.ButtonStyle.success)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        s = self.s
        async with s.lock:
            if s.done:
                await interaction.response.edit_message(content="This trade is over.", view=None)
                return
            if s.rev != self.rev:
                await interaction.response.edit_message(content="The trade changed while you were deciding. Check it and press Confirm again.", view=None)
                return
            s.confirmed.add(self.user_id)
            await finish_confirm(s, interaction, edit_ephemeral="✅ Confirmed.")

    @discord.ui.button(label="Go back", style=discord.ButtonStyle.secondary)
    async def back(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="OK, you haven't confirmed.", view=None)


class TradeSearchModal(discord.ui.Modal, title="Find a club"):
    text = discord.ui.TextInput(label="Part of the club's name (empty shows all)", required=False, max_length=40)

    def __init__(self, view: "TradeEditView"):
        super().__init__()
        self.edit_view = view

    async def on_submit(self, interaction: discord.Interaction):
        self.edit_view.search = str(self.text.value or "").strip()
        self.edit_view.page = 0
        await interaction.response.edit_message(**await self.edit_view.payload())


class TradeEditView(discord.ui.View):
    """Private editor for one side of a trade: pick clubs to add (1 copy each time) or take one copy off."""

    PAGE = 25

    def __init__(self, session: TradeSession, editor_id: int, owner_id: int):
        super().__init__(timeout=300)
        self.s, self.editor_id, self.owner_id = session, editor_id, owner_id
        self.page = 0
        self.search = ""
        self.offerable: dict = {}

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.editor_id:
            await interaction.response.send_message("This is somebody else's editor.", ephemeral=True)
            return False
        if self.s.done:
            await interaction.response.edit_message(content="This trade is over.", embed=None, view=None)
            return False
        return True

    async def payload(self) -> dict:
        s = self.s
        rows = await trade_offerable(self.owner_id, s.tier, self.search)
        self.offerable = {row.club_id: (row, most) for row, most in rows}
        pages = max(1, -(-len(rows) // self.PAGE))
        self.page = max(0, min(self.page, pages - 1))
        shown = rows[self.page * self.PAGE:(self.page + 1) * self.PAGE]
        self.clear_items()
        whose = "your" if self.owner_id == self.editor_id else f"{s.names[self.owner_id]}'s"
        side = s.sides[self.owner_id]
        if shown:
            options = []
            for row, most in shown:
                have = side.get(row.club_id, 0)
                mark = ("⭐ " if row.club.is_legacy else "") + ("🟣 " if row.club.is_secret else "")
                options.append(discord.SelectOption(
                    label=f"{mark}{row.club.name}"[:100], value=str(row.club_id),
                    description=f"can give up to {most} · offering {have}"[:100],
                ))
            add = discord.ui.Select(placeholder="Add clubs (1 copy of each one you pick)", options=options, min_values=1, max_values=len(options), row=0)
            add.callback = self.on_add
            self.add_item(add)
        if side:
            options = [
                discord.SelectOption(label=f"{s.clubs[club_id].name}"[:90] + (f" ×{qty}" if qty > 1 else ""), value=str(club_id), description="take one copy off")
                for club_id, qty in sorted(side.items(), key=lambda kv: s.clubs[kv[0]].name.lower())
            ][:25]
            rem = discord.ui.Select(placeholder="Take a copy off", options=options, min_values=1, max_values=len(options), row=1)
            rem.callback = self.on_remove
            self.add_item(rem)
        prev = discord.ui.Button(label="Prev", emoji="◀️", disabled=self.page <= 0, row=2)
        prev.callback = self.on_prev
        nxt = discord.ui.Button(label="Next", emoji="▶️", disabled=self.page >= pages - 1, row=2)
        nxt.callback = self.on_next
        find = discord.ui.Button(label="Search", emoji="🔍", row=2)
        find.callback = self.on_search
        clear = discord.ui.Button(label="Clear side", emoji="🗑️", style=discord.ButtonStyle.danger, disabled=not side, row=2)
        clear.callback = self.on_clear
        done = discord.ui.Button(label="Done", emoji="✔️", style=discord.ButtonStyle.success, row=2)
        done.callback = self.on_done
        for item in (prev, nxt, find, clear, done):
            self.add_item(item)
        text = f"Editing **{whose}** side · {s.count(self.owner_id)}/{TRADE_MAX_SIDE} clubs · {len(rows)} club{'s' if len(rows) != 1 else ''} can be given"
        if self.search:
            text += f" (search: *{self.search}*)"
        if not rows:
            text += "\n\nNothing to add: they need a duplicate of a club (and a copy of this version) to give it."
        embed = discord.Embed(title="✏️ Edit a trade side", description=text + f"\n\nPage {self.page + 1}/{pages}", color=GOLD)
        embed.add_field(name="Now on this side", value=trade_lines(side, s.clubs)[:1000], inline=False)
        return {"embed": embed, "view": self}

    async def changed(self, interaction: discord.Interaction, note: str):
        self.s.touch(note)
        await interaction.response.edit_message(**await self.payload())
        await self.s.refresh()

    async def on_add(self, interaction: discord.Interaction):
        s = self.s
        async with s.lock:
            if s.done:
                await interaction.response.edit_message(content="This trade is over.", embed=None, view=None)
                return
            side = s.sides[self.owner_id]
            added = []
            full = False
            for value in interaction.data.get("values", []):
                club_id = int(value)
                if club_id not in self.offerable:
                    continue
                row, most = self.offerable[club_id]
                if side.get(club_id, 0) >= most:
                    continue
                if s.count(self.owner_id) >= TRADE_MAX_SIDE:
                    full = True
                    break
                side[club_id] = side.get(club_id, 0) + 1
                s.clubs[club_id] = row.club
                added.append(row.club.name)
            if not added:
                await interaction.response.edit_message(**await self.payload())
                if full:
                    await interaction.followup.send(f"A side can hold {TRADE_MAX_SIDE} clubs at most.", ephemeral=True)
                return
            await self.changed(interaction, f"{interaction.user.display_name} added {', '.join(added)[:150]} to {s.names[self.owner_id]}'s side.")
            if full:
                await interaction.followup.send(f"A side can hold {TRADE_MAX_SIDE} clubs at most, so the rest weren't added.", ephemeral=True)

    async def on_remove(self, interaction: discord.Interaction):
        s = self.s
        async with s.lock:
            side = s.sides[self.owner_id]
            removed = []
            for value in interaction.data.get("values", []):
                club_id = int(value)
                if side.get(club_id, 0) > 0:
                    side[club_id] -= 1
                    if side[club_id] <= 0:
                        del side[club_id]
                    removed.append(s.clubs[club_id].name)
            if not removed:
                await interaction.response.edit_message(**await self.payload())
                return
            await self.changed(interaction, f"{interaction.user.display_name} took {', '.join(removed)[:150]} off {s.names[self.owner_id]}'s side.")

    async def on_clear(self, interaction: discord.Interaction):
        async with self.s.lock:
            self.s.sides[self.owner_id].clear()
            await self.changed(interaction, f"{interaction.user.display_name} cleared {self.s.names[self.owner_id]}'s side.")

    async def on_prev(self, interaction: discord.Interaction):
        self.page -= 1
        await interaction.response.edit_message(**await self.payload())

    async def on_next(self, interaction: discord.Interaction):
        self.page += 1
        await interaction.response.edit_message(**await self.payload())

    async def on_search(self, interaction: discord.Interaction):
        await interaction.response.send_modal(TradeSearchModal(self))

    async def on_done(self, interaction: discord.Interaction):
        self.stop()
        await interaction.response.edit_message(content="Done. Press **Confirm** under the trade when you're happy with it.", embed=None, view=None)


class BountyGroup(commands.GroupCog, name="sacrifice"):
    """Sacrifice clubs on the altar, and buy Dark Void copies in the Dark Void Market."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        MARKET_BOT[0] = self.bot
        try:
            self.bot.add_dynamic_items(load_sibling("market").MarketBuyButton)  # the Buy button under a market announcement
        except Exception:
            log.exception("Could not add the market Buy button")

    async def cog_unload(self):
        try:
            self.bot.remove_dynamic_items(load_sibling("market").MarketBuyButton)
        except Exception:
            pass

    async def market_admin(self, interaction: discord.Interaction) -> bool:
        allowed = await is_admin(interaction)
        if not allowed and interaction.guild is not None:
            allowed = bool(getattr(interaction.user, "guild_permissions", None) and interaction.user.guild_permissions.manage_guild)
        if not allowed:
            await interaction.response.send_message("Only admins (Manage Server) can change the market messages.", ephemeral=True)
        return allowed

    @app_commands.command(name="marketchannel", description="Admins: the channel where a message is posted when a club enters the Dark Void Market")
    @app_commands.describe(channel="The channel for the messages (leave empty to turn them off)")
    async def marketchannel(self, interaction: discord.Interaction, channel: discord.TextChannel | None = None):
        if not await self.market_admin(interaction):
            return
        market = load_sibling("market")
        config = await market.load_settings()
        config.channel_id = channel.id if channel is not None else None
        await config.asave(update_fields=["channel_id"])
        on_altar = [cid async for cid in Bounty.objects.filter(active=True).values_list("club_id", flat=True)]
        await BountyListing.objects.filter(announced=False).exclude(club_id__in=on_altar).aupdate(announced=True)  # what is in the market now is not announced afterwards (clubs on the altar still are, when they come back)
        if channel is None:
            await interaction.response.send_message("✅ The Dark Void Market messages are off.", ephemeral=True)
        else:
            await interaction.response.send_message(f"✅ A message with a Buy button will be posted in {channel.mention} whenever a club enters the Dark Void Market.", ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @app_commands.command(name="marketpingrole", description="Admins: the role that is pinged when a club enters the Dark Void Market")
    @app_commands.describe(role="The role to ping (leave empty to turn the ping off)")
    async def marketpingrole(self, interaction: discord.Interaction, role: discord.Role | None = None):
        if not await self.market_admin(interaction):
            return
        config = await load_sibling("market").load_settings()
        config.ping_role_id = role.id if role is not None else None
        await config.asave(update_fields=["ping_role_id"])
        if role is None:
            await interaction.response.send_message("✅ The market messages won't ping anyone.", ephemeral=True)
        else:
            await interaction.response.send_message(f"✅ {role.mention} will be pinged when a club enters the Dark Void Market.", ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @app_commands.command(name="graveyard", description="See every club you have sacrificed, like your gallery")
    async def graveyard(self, interaction: discord.Interaction):
        await interaction.response.defer()
        player, _ = await Player.objects.aget_or_create(discord_id=interaction.user.id)
        grave = graveyard_of(player.extra_data)
        if not grave:
            await interaction.followup.send("Your graveyard is empty. Clubs you give to the altar (/sacrifice altar) will rest here from now on.")
            return
        album = await load_groups(player)
        album_title = clean_title((player.extra_data or {}).get(TITLE_KEY, ""))
        if not album_title:
            name = clean_title(interaction.user.display_name, 18)
            album_title = f"{name}'s album" if name else "My album"
        pages, family_pages, clubs, copies = build_graveyard_pages(album, grave, album_title)
        if not pages:
            await interaction.followup.send("Your graveyard is empty.")
            return
        view = GraveyardView(interaction.user.id, pages, family_pages, album_title, clubs, copies)
        embed, file = await view.render()
        view.message = await interaction.followup.send(embed=embed, file=file, view=view, wait=True)

    @app_commands.command(name="altar", description="Sacrifice clubs on the altar to the running bounties for coins")
    async def list_bounties(self, interaction: discord.Interaction):
        """Sacrifice clubs on the altar to the running bounties for coins. When one is full, a new one appears."""
        if not settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return
        await interaction.response.defer()
        bounties = await ensure_bounties()
        if not bounties:
            await interaction.followup.send("There are no bounties right now.")
            return
        view = BountyView(interaction.user.id, bounties)
        view.origin = interaction
        payload = await view.payload()
        await interaction.followup.send(embed=payload["embed"], view=view, files=payload["attachments"])

    @app_commands.command(name="market", description="Dark Void Market: buy Dark Void ⛓️ copies of sacrificed clubs")
    async def market(self, interaction: discord.Interaction):
        if not settings.currency_name:
            await interaction.response.send_message("Currency is not enabled.", ephemeral=True)
            return
        await load_sibling("market").run_market(interaction)


class TradeGroup(commands.GroupCog, name="clubtrade"):
    """Trade clubs with another player: up to 10 per side, and you can negotiate."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="start", description="Open a trade of one version (up to 10 clubs each side). Both of you can edit it")
    @app_commands.describe(
        user="The player to trade with",
        type="The version of every club in the trade (normal, shiny, prismatic...)",
        give="Optional: a club you give to start with (the ones with the most copies come first)",
        want="Optional: a club you want from them to start with",
    )
    @app_commands.choices(type=[app_commands.Choice(name=name, value=value) for name, value in TRADE_TYPES])
    async def start(self, interaction: discord.Interaction, user: discord.User, type: app_commands.Choice[str], give: str | None = None, want: str | None = None):
        tier = type.value
        if user.bot or user.id == interaction.user.id:
            await interaction.response.send_message("Pick another player to trade with (not yourself or a bot).", ephemeral=True)
            return
        session = TradeSession(interaction.user.id, user.id, interaction.user.display_name, user.display_name, tier)
        for owner, value, who, you in ((interaction.user.id, give, interaction.user, True), (user.id, want, user, False)):
            if not value:
                continue
            try:
                club_id = int(value)
            except ValueError:
                await interaction.response.send_message("Please pick the clubs from the lists that appear as you type.", ephemeral=True)
                return
            code, row = await trade_check(owner, club_id, tier)
            if code:
                await interaction.response.send_message(trade_problem(code, row.club if row else None, tier, owner, you), ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
                return
            session.sides[owner][club_id] = 1
            session.clubs[club_id] = row.club
        old = TRADE_SESSIONS.get(interaction.user.id)
        if old is not None and not old.done:
            await old.end(f"↩️ {interaction.user.display_name} opened a new trade, so this one is cancelled.")
        session.note = f"{interaction.user.display_name} opened the trade."
        kwargs = await session.payload()
        kwargs["allowed_mentions"] = discord.AllowedMentions(users=[user])  # the other player is pinged once, here
        await interaction.response.send_message(content=user.mention, **kwargs)
        try:
            sent = await interaction.original_response()
            try:
                session.message = await sent.channel.fetch_message(sent.id)  # a normal message, so it can still be edited after 15 minutes
            except Exception:
                session.message = sent
        except discord.HTTPException:
            session.message = None
        TRADE_SESSIONS[interaction.user.id] = session

    @staticmethod
    def _picked(interaction: discord.Interaction, name: str):
        value = getattr(interaction.namespace, name, None)
        return getattr(value, "value", value)

    @start.autocomplete("give")
    async def give_autocomplete(self, interaction: discord.Interaction, current: str):
        return await trade_choices(interaction.user.id, str(self._picked(interaction, "type") or ""), current)

    @start.autocomplete("want")
    async def want_autocomplete(self, interaction: discord.Interaction, current: str):
        other = self._picked(interaction, "user")
        other_id = getattr(other, "id", other)
        try:
            other_id = int(other_id)
        except (TypeError, ValueError):
            return []
        return await trade_choices(other_id, str(self._picked(interaction, "type") or ""), current)



class AdminClubGroup(commands.GroupCog, name="adminclub"):
    """Commands for the bot owner and admins."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="itemgive")
    @app_commands.describe(user="Who gets the items", item="Which shop item (start typing)", amount=f"How many (1-{GIVE_MAX})")
    async def itemgive(
        self,
        interaction: discord.Interaction,
        user: discord.User,
        item: str,
        amount: app_commands.Range[int, 1, GIVE_MAX] = 1,
    ):
        """Bot owner only: give someone shop items for free (no clubs)."""
        try:
            allowed = await interaction.client.is_owner(interaction.user)
        except Exception:
            log.exception("Could not check the bot owner")
            allowed = False
        if not allowed:
            await interaction.response.send_message("Only the bot owner can use this command.", ephemeral=True)
            return
        if user.bot:
            await interaction.response.send_message("You can't give items to a bot.", ephemeral=True)
            return
        key = item
        if key not in GIVE_ITEMS:
            await interaction.response.send_message("Pick one of the stored shop items from the list.", ephemeral=True)
            return
        info = SHOP_ITEMS[key]
        if info.get("once") or info.get("derby_once"):  # something you only get once: an owner gets its price in coins instead
            player, _ = await Player.objects.aget_or_create(discord_id=user.id)
            if (info.get("once") and get_inventory(player.extra_data).get(key)) or already_unlocked(player.extra_data, key):
                if settings.currency_name and info.get("price"):
                    await player.add_money(info["price"])
                    await interaction.response.send_message(
                        f"🎁 {user.mention} already has the {info['name']}, so they got **{info['price']} {settings.currency_name}** instead.",
                        allowed_mentions=discord.AllowedMentions(users=[user]),
                    )
                else:
                    await interaction.response.send_message(f"{user.mention} already has the {info['name']}.", ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
                return
        added, now_have = await give_item(user.id, key, amount)
        if not added:
            await interaction.response.send_message(f"{user.mention} already has the {info['name']}.", ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
            return
        text = f"🎁 {interaction.user.mention} gave {user.mention} **{added}x {info['emoji']} {info['name']}**!"
        if added < amount:
            text += f"\n-# They can only hold {now_have} of these, so that's all they got."
        await interaction.response.send_message(text, allowed_mentions=discord.AllowedMentions(users=[user]))

    @itemgive.autocomplete("item")
    async def itemgive_autocomplete(self, interaction: discord.Interaction, current: str):
        """The item picker: every stored item of both shops (Discord only shows 25 at a time)."""
        needle = (current or "").strip().lower()
        out = []
        for key in GIVE_ITEMS:
            name = SHOP_ITEMS[key]["name"]
            if needle in name.lower() or needle in key.lower():
                out.append(app_commands.Choice(name=f"{SHOP_ITEMS[key]['emoji']} {name}"[:100], value=key))
            if len(out) >= 25:
                break
        return out

    @app_commands.command(name="spawnchannel", description="Admins: pick the channel where clubs spawn by themselves (no channel = off)")
    @app_commands.describe(channel="The one channel for natural spawns. Leave empty to turn them off")
    async def spawnchannel(self, interaction: discord.Interaction, channel: discord.TextChannel | None = None):
        allowed = await is_admin(interaction)
        if not allowed and interaction.guild is not None:
            allowed = bool(getattr(interaction.user, "guild_permissions", None) and interaction.user.guild_permissions.manage_guild)
        if not allowed:
            await interaction.response.send_message("Only admins (Manage Server) can set the spawn channel.", ephemeral=True)
            return
        cog = interaction.client.get_cog("SpawnCog")
        if cog is None:
            await interaction.response.send_message("Natural spawns aren't loaded right now.", ephemeral=True)
            return
        if channel is None:
            await cog.set_channel(None)
            await interaction.response.send_message("✅ Natural club spawns are off.", ephemeral=True)
            return
        me = channel.guild.me if channel.guild is not None else None
        if me is not None:
            perms = channel.permissions_for(me)
            missing = [name for name, ok in (("View Channel", perms.view_channel), ("Send Messages", perms.send_messages), ("Embed Links", perms.embed_links), ("Attach Files", perms.attach_files)) if not ok]
            if missing:
                await interaction.response.send_message(f"I need these permissions in {channel.mention} first: {', '.join(missing)}.", ephemeral=True)
                return
        await cog.set_channel(channel.id)
        await interaction.response.send_message(
            f"✅ A club will spawn in {channel.mention} every {load_sibling('spawn').SPAWN_MINUTES} minutes, as long as someone sent a message there in that time. The first one is due in {load_sibling('spawn').SPAWN_MINUTES} minutes.",
            ephemeral=True,
        )


class QuestsGroup(commands.GroupCog, name=QUESTS_GROUP):
    """/quests weekly and /quests daily."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="weekly", description="See your weekly quests and claim your rewards.")
    async def weekly(self, interaction: discord.Interaction):
        await interaction.response.defer()
        state, tokens = await quest_snapshot(interaction.user.id)
        view = QuestView(interaction.user.id, state, tokens)
        view.message = await interaction.followup.send(embed=view.make_embed(), view=view, wait=True)

    @app_commands.command(name="daily", description="See today's quests and claim your rewards. New ones every day.")
    async def daily(self, interaction: discord.Interaction):
        await interaction.response.defer()
        state = await daily_snapshot(interaction.user.id)
        view = DailyQuestView(interaction.user.id, state)
        view.message = await interaction.followup.send(embed=view.make_embed(), view=view, wait=True)


class RedCardGroup(commands.GroupCog, name=REDCARD_GROUP):
    """Red Card Run: turn cards over for prizes, but don't find the red card!"""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="run", description="Turn over cards for prizes. Pick a normal or an extreme run. A red card loses it all!")
    async def run(self, interaction: discord.Interaction):
        status = await rc_menu_status(interaction.user.id)
        view = RedCardPickView(interaction.user.id, status)
        await interaction.response.send_message(embed=rc_menu_embed(status), view=view, ephemeral=True)
        try:
            view.message = await interaction.original_response()
        except discord.HTTPException:
            pass


FRAME_WARM_TASKS: list = []


def warm_frames():
    """Draw every detailed frame once at the size of the frame pictures (a frame takes a second or two the first time), so the pages open fast."""
    module = load_sibling("frames_hd")
    for key in module.FRAMES:
        try:
            module.window(key, 340, 340, 28)
        except Exception:
            log.exception("Could not warm up the %s frame", key)


async def setup(bot):
    post_save.connect(give_coin, sender=BallInstance, dispatch_uid=UID)
    try:
        FRAME_WARM_TASKS.append(asyncio.create_task(asyncio.to_thread(warm_frames)))
    except Exception:
        log.exception("Could not start the frame warm-up")
    # Each cog is added on its own, so one that fails is logged and skipped instead of taking the
    # other commands down with it.
    try:
        await bot.add_cog(Scudettini(bot))
    except Exception:
        log.exception("Could not add the daily coins commands")
    for cog in (ClubGroup, ClubPackGroup, ClubGame, PenaltyGroup, ScoutTrips, AuctionGroup, RedCardGroup, QuestsGroup, AdminClubGroup, TradeGroup, BountyGroup):
        try:
            await bot.add_cog(cog(bot))
        except Exception:
            log.exception("Could not add %s", cog.__name__)
    try:
        await load_sibling("derby").setup(bot)
    except Exception:
        log.exception("Could not add the Derby Clash commands")
    try:
        await load_sibling("season").setup(bot)
    except Exception:
        log.exception("Could not add the Season commands")
    try:
        await load_sibling("spawn").setup(bot)
    except Exception:
        log.exception("Could not add the natural club spawns")
    try:
        await load_sibling("agent").setup(bot)
    except Exception:
        log.exception("Could not add the Transfer Agent")
    try:
        await load_sibling("champions").setup(bot)
    except Exception:
        log.exception("Could not add the Champions League")
    try:
        await load_sibling("bank").setup(bot)
    except Exception:
        log.exception("Could not add the bank commands")
    try:
        await load_sibling("sangue").setup(bot)
    except Exception:
        log.exception("Could not add the Sangue commands")
    try:
        await load_sibling("events").setup(bot)
    except Exception:
        log.exception("Could not add the events commands")
    try:
        await load_sibling("find").setup(bot)
    except Exception:
        log.exception("Could not add the find commands")
    try:
        await load_sibling("bingo").setup(bot)
    except Exception:
        log.exception("Could not add the bingo commands")
    try:
        await load_sibling("picks").setup(bot)
    except Exception:
        log.exception("Could not add the picks commands")
    try:
        await load_sibling("dailydeal").setup(bot)
    except Exception:
        log.exception("Could not add the daily deal command")


async def teardown(bot):
    post_save.disconnect(sender=BallInstance, dispatch_uid=UID)
