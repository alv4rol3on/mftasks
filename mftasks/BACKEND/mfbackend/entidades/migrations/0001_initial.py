from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import random


# Datos extraídos de csc.xlsx (65 filas, 13 campañas)
# Corrección de encoding: Híbrido, Préstamos, Protección, etc.
CSC_DATA = {
    "BBVA": ["Tarjetas Out", "Tarjetas Híbrido", "Portafolio Out", "Operaciones Out", "Préstamos Híbrido", "Préstamos Out", "Operaciones Híbrido", "Tarjetas Start"],
    "Scotiabank": ["Tarjetas Out"],
    "Grupo EFE": ["Fonocompras", "Recurrente", "Dormidos", "Nuevos", "Inbound", "Financiera Efectiva", "Outbound"],
    "Davivienda Panamá": ["Davivienda", "Unicef", "Préstamos"],
    "Unicef": ["Digital", "Retenciones"],
    "Banbif": ["Préstamos Libre de Disposición"],
    "Oncosalud": ["Convenios"],
    "BBVA Convenios": ["Nacional", "Lima", "Trujillo", "Chiclayo", "Huaraz", "Iquitos", "Cajamarca", "Puno", "Tarapoto", "Norte Chico", "Lima Call", "Arequipa", "Apurimac", "Pucallpa", "Ica", "Tacna"],
    "Unicef Retenciones": ["Upgrade Circulo", "Upgrade Linea", "Reactivación", "Saving", "Extracash", "Gracias", "Inbound"],
    "BBVA Seguros": ["Protección Múltiple", "Renta Hospitalaria", "RH ALTAS", "PM ALTAS"],
    "BCP Convenios": ["Protección Múltiple", "Renta Hospitalaria", "RH ALTAS", "PM ALTAS"],
    "Scotiabank convenios": ["Nacional", "Lima", "Trujillo", "Chiclayo", "Iquitos", "Lima Call", "Huancayo", "Call Provincia", "Pucallpa"],
    "Diners": ["TC"],
}


def seed_entidades(apps, schema_editor):
    Entidad = apps.get_model("entidades", "Entidad")
    Campana = apps.get_model("entidades", "Campana")
    SubCampana = apps.get_model("entidades", "SubCampana")

    for campana_nombre, subs in CSC_DATA.items():
        entidad, _ = Entidad.objects.get_or_create(
            nombre=campana_nombre,
            defaults={
                "razon_social": campana_nombre,
                "activo": True,
                "correo": "",
                "telefono": "",
                "direccion": "",
            },
        )
        campana, _ = Campana.objects.get_or_create(
            entidad=entidad,
            nombre=campana_nombre,
            defaults={
                "codigo": campana_nombre[:30].upper().replace(" ", "_")[:30],
                "activo": True,
            },
        )
        if not campana.codigo:
            campana.codigo = campana_nombre[:30].upper().replace(" ", "_")[:30]
            campana.save(update_fields=["codigo"])

        for sub in subs:
            codigo = f"{campana.codigo}_{sub[:15].upper().replace(' ', '_')}"[:40]
            codigo = codigo.replace("Í", "I").replace("Á", "A").replace("É", "E").replace("Ó", "O").replace("Ú", "U")
            try:
                SubCampana.objects.get_or_create(
                    campana=campana,
                    nombre=sub,
                    defaults={"codigo": codigo, "activo": True},
                )
            except Exception as exc:
                if "UNIQUE constraint failed" in str(exc) and "codigo" in str(exc):
                    for _ in range(5):
                        alt = f"{codigo[:35]}_{random.randint(1000, 9999)}"[:40]
                        try:
                            SubCampana.objects.get_or_create(
                                campana=campana,
                                nombre=sub,
                                defaults={"codigo": alt, "activo": True},
                            )
                            break
                        except Exception:
                            continue
                    else:
                        raise
                else:
                    raise


def unseed_entidades(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Campana',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre', models.CharField(max_length=100)),
                ('codigo', models.CharField(blank=True, max_length=30)),
                ('activo', models.BooleanField(default=True)),
                ('eliminado', models.BooleanField(db_index=True, default=False)),
                ('fecha_eliminacion', models.DateTimeField(blank=True, null=True)),
                ('fecha_creacion', models.DateTimeField(auto_now_add=True)),
                ('eliminado_por', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='campanas_eliminadas', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'campanas_campana',
            },
        ),
        migrations.CreateModel(
            name='SubCampana',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre', models.CharField(max_length=100)),
                ('codigo', models.CharField(blank=True, max_length=40)),
                ('activo', models.BooleanField(default=True)),
                ('eliminado', models.BooleanField(db_index=True, default=False)),
                ('fecha_eliminacion', models.DateTimeField(blank=True, null=True)),
                ('fecha_creacion', models.DateTimeField(auto_now_add=True)),
                ('campana', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='subcampanas', to='entidades.campana')),
                ('eliminado_por', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='subcampanas_eliminadas', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'campanas_subcampana',
            },
        ),
        migrations.CreateModel(
            name='PermisoCampana',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('fecha_otorgado', models.DateTimeField(auto_now_add=True)),
                ('campana', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='permisos', to='entidades.campana')),
                ('subcampana', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='permisos', to='entidades.subcampana')),
                ('usuario', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='permisos_campana', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'campanas_permisocampana',
            },
        ),
        migrations.CreateModel(
            name='Entidad',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre', models.CharField(max_length=150)),
                ('razon_social', models.CharField(blank=True, max_length=200)),
                ('ruc', models.CharField(blank=True, max_length=20, null=True, unique=True)),
                ('correo', models.EmailField(blank=True, max_length=254)),
                ('telefono', models.CharField(blank=True, max_length=20)),
                ('direccion', models.CharField(blank=True, max_length=255)),
                ('activo', models.BooleanField(default=True)),
                ('eliminado', models.BooleanField(db_index=True, default=False)),
                ('fecha_eliminacion', models.DateTimeField(blank=True, null=True)),
                ('fecha_creacion', models.DateTimeField(auto_now_add=True)),
                ('eliminado_por', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='entidades_eliminadas', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'clientes_entidad',
            },
        ),
        migrations.AddField(
            model_name='campana',
            name='entidad',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='campanas', to='entidades.entidad'),
        ),
        migrations.AddIndex(
            model_name='subcampana',
            index=models.Index(fields=['campana', 'activo'], name='campanas_su_campana_0dee89_idx'),
        ),
        migrations.AddConstraint(
            model_name='subcampana',
            constraint=models.UniqueConstraint(condition=models.Q(('eliminado', False)), fields=('campana', 'nombre'), name='uniq_subcampana_campana_nombre_activo'),
        ),
        migrations.AddConstraint(
            model_name='subcampana',
            constraint=models.UniqueConstraint(condition=models.Q(('eliminado', False)), fields=('codigo',), name='uniq_subcampana_codigo_activo'),
        ),
        migrations.AddIndex(
            model_name='permisocampana',
            index=models.Index(fields=['usuario'], name='campanas_pe_usuario_8a7774_idx'),
        ),
        migrations.AddConstraint(
            model_name='permisocampana',
            constraint=models.CheckConstraint(check=models.Q(models.Q(('campana__isnull', False), ('subcampana__isnull', True)), models.Q(('campana__isnull', True), ('subcampana__isnull', False)), _connector='OR'), name='chk_permiso_xor'),
        ),
        migrations.AddConstraint(
            model_name='permisocampana',
            constraint=models.UniqueConstraint(condition=models.Q(('campana__isnull', False)), fields=('usuario', 'campana'), name='uniq_permiso_usuario_campana'),
        ),
        migrations.AddConstraint(
            model_name='permisocampana',
            constraint=models.UniqueConstraint(condition=models.Q(('subcampana__isnull', False)), fields=('usuario', 'subcampana'), name='uniq_permiso_usuario_subcampana'),
        ),
        migrations.AddConstraint(
            model_name='entidad',
            constraint=models.UniqueConstraint(condition=models.Q(('eliminado', False)), fields=('nombre',), name='uniq_entidad_nombre_activo'),
        ),
        migrations.AddIndex(
            model_name='campana',
            index=models.Index(fields=['activo'], name='campanas_ca_activo_499315_idx'),
        ),
        migrations.AddIndex(
            model_name='campana',
            index=models.Index(fields=['entidad', 'activo'], name='campanas_entidad_activo_idx'),
        ),
        migrations.AddConstraint(
            model_name='campana',
            constraint=models.UniqueConstraint(condition=models.Q(('eliminado', False)), fields=('entidad', 'nombre'), name='uniq_campana_entidad_nombre_activo'),
        ),
        migrations.AddConstraint(
            model_name='campana',
            constraint=models.UniqueConstraint(condition=models.Q(('eliminado', False)), fields=('codigo',), name='uniq_campana_codigo_activo'),
        ),
        migrations.RunPython(seed_entidades, unseed_entidades),
    ]
