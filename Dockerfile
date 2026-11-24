FROM php:8.3-apache

COPY --from=composer:2 /usr/bin/composer /usr/bin/composer

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1

WORKDIR /var/www/html

RUN apt-get update \
    && apt-get install -y --no-install-recommends libsqlite3-dev python3 python3-venv unzip \
    && docker-php-ext-install pdo_sqlite \
    && a2enmod rewrite \
    && sed -i 's/^Listen 80$/Listen 10000/' /etc/apache2/ports.conf \
    && sed -i 's/<VirtualHost \*:80>/<VirtualHost *:10000>/' /etc/apache2/sites-available/000-default.conf \
    && rm -rf /var/lib/apt/lists/*

COPY composer.json composer.lock ./

RUN composer install --no-dev --no-interaction --prefer-dist --optimize-autoloader

COPY . .

RUN python3 -m venv /opt/venv \
    && pip install --no-cache-dir -r engine/requirements.txt \
    && printf 'upload_max_filesize=12M\npost_max_size=50M\n' > /usr/local/etc/php/conf.d/uploads.ini

EXPOSE 10000

CMD ["sh", "-c", "mkdir -p storage/db storage/jobs storage/profile_images && chown www-data:www-data storage storage/db storage/jobs storage/profile_images && exec apache2-foreground"]
