from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("tasks", "0053_calendario_laboral"),
    ]

    operations = [
        migrations.CreateModel(
            name="Feriado",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "nombre",
                    models.CharField(
                        max_length=150,
                        verbose_name="Nombre del feriado",
                    ),
                ),
                (
                    "fecha_inicio",
                    models.DateField(verbose_name="Fecha de inicio"),
                ),
                (
                    "fecha_fin",
                    models.DateField(verbose_name="Fecha de fin"),
                ),
                ("actualizado", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "Feriado",
                "verbose_name_plural": "Feriados",
                "ordering": ["fecha_inicio", "fecha_fin", "nombre"],
            },
        ),
    ]
