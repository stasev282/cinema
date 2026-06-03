import datetime
import telebot
import os
from central_cinema import calculate_metrics, month_metrics

today = datetime.datetime.now().strftime('%Y-%m-%d')

token = os.getenv('TELEGRAM_TOKEN')
pg_user = os.getenv('PG_USER')
pg_password = os.getenv('PG_PASSWORD')
pg_host = os.getenv('PG_HOST')

message = calculate_metrics(pg_user, pg_password, pg_host, today)
files = month_metrics(pg_user, pg_password, pg_host, today)

bot = telebot.TeleBot(token)

# Отправляем сообщение
user = '529811543' #впиши свой id в телеграмм
bot.send_message(user, message, parse_mode = 'MARKDOWN')

# Отправляем изображение графика
for file in files:
    image_path = file  # путь к локальному файлу с изображением
    image = open(image_path, 'rb')
    bot.send_photo(user, image)
