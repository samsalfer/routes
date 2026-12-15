# Rutas

Reparte trabajos entre trabajadores y ordena sus rutas teniendo en cuenta el tiempo de viaje y el tiempo de trabajo de cada parada (corto o largo).

```bash
uv run streamlit run app.py
```

- Los minutos del trabajo corto y del largo, la jornada y los trabajadores se cambian en la barra lateral.
- Los trabajos se editan en la tabla o se importan desde un CSV con las columnas `nombre,ubicacion,tipo`. `ubicacion` puede ser una dirección o `lat, lon` y `tipo` es `corto` o `largo`.
- Con una clave gratuita de [OpenRouteService](https://openrouteservice.org/dev/#/signup) se buscan las direcciones y se usan tiempos reales por carretera. Sin clave se estima en línea recta.
- «Guardar todo» guarda la configuración en `config.json` (incluida la clave) y los trabajos en `trabajos.csv`.

## Publicar en Streamlit Community Cloud (pruebas)

1. Sube este repositorio a GitHub (mejor privado: así puedes limitar quién ve la app).
2. En [share.streamlit.io](https://share.streamlit.io) crea una app con este repositorio y `app.py` como fichero principal.
3. En *Advanced settings → Secrets* añade:
   ```toml
   ORS_API_KEY = "tu-clave"
   ```
   Con la clave en Secrets la app no muestra el campo de la clave.

En la nube no se conserva lo que guarda «Guardar todo» cuando la app se reinicia: usa el CSV para importar y exportar los trabajos.
