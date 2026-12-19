# Catálogo inicial de ensinanzas de FP (0.3.0)

`fp_catalog_2026.csv` contén códigos e denominacións oficiais extraídos das listaxes da Dirección Xeral de Formación Profesional (curso 2026–2027):

- Oferta ordinaria (grao básico, medio e superior): https://www.edu.xunta.gal/fp/webfm_send/11784
- Cursos de especialización: https://www.edu.xunta.gal/fp/webfm_send/11789
- Programas formativos básicos: https://www.edu.xunta.gal/fp/webfm_send/11783
- Índice das fontes: https://www.edu.xunta.gal/fp/oferta-fp

Consulta: 19/12/2026. Extracción por código (D1/D2/D3/E2/E3/P1), deduplicación e revisión das denominacións partidas entre liñas. Inclúe 188 códigos; os 27 grupos de familia están definidos na migración 0005 (incluída IAD, agrupación da Xunta). O catálogo **non** contén asignacións a centros, oferta de prazas, datos persoais nin atribucións docentes. Non se considera un listado completo das variantes de oferta modular e dual intensiva. O selector permite engadir novas ensinanzas desde o panel de xestión. Os códigos e denominacións son datos identificadores oficiais da Xunta; non se reproducen os documentos de oferta.

A migración 0005 utiliza este ficheiro de referencia fixo. Non modificalo para futuros cambios: empregar novas migracións ou o mantemento do catálogo.

## Catálogo docente e atribucións (0.4.0)

Migración 0007: dous códigos LOGSE adicionais (190 ensinanzas FP en total), 326 especialidades agrupadas en oito corpos de participación do concurso de traslados, 2.629 relacións especialidade–módulo (1.711 pares ciclo–módulo de 115 ciclos de grao medio e superior) e 106 relacións de ensinanza xeral (85 do RD 286/2023 e 21 de Primaria, atención á diversidade e EOI). Non se modifican os ficheiros semente de 0005.

- `teaching_specialties_2026.csv`: DOG 211, 4/11/2026, anexos IX–XVI, [concurso de traslados](https://www.xunta.gal/dog/Publicados/2026/20261104/AnuncioG0761-191026-0001_gl.pdf). Códigos de participación, non unha enumeración exhaustiva dos corpos administrativos a extinguir ou catedráticos.
- `fp_attributions_2026.csv`: [Real Decreto 499/2024](https://www.boe.es/buscar/doc.php?id=BOE-A-2024-10684) e [Real Decreto 500/2024](https://www.boe.es/buscar/doc.php?id=BOE-A-2024-10685), anexos de especialidades do profesorado por título e módulo. Cruzamento conservador dos títulos coa oferta oficial galega. Exclúense títulos ambiguos, idiomas sen especificar e persoal experto sen código docente. Non abrangue aínda todos os ciclos, FP básica, cursos de especialización ou outras variantes. As familias non implican atribución.
- `general_attributions_2026.csv`: [RD 286/2023](https://www.boe.es/buscar/doc.php?id=BOE-A-2023-9553), anexos I–II; [RD 1594/2011](https://www.boe.es/buscar/doc.php?id=BOE-A-2011-17630), art. 3; especialidades de EOI do DOG citado. Cobertura inicial parcial, pendente de ampliar a normativa propia de Galicia (incluída lingua galega na secundaria), ensinanzas artísticas e outros ámbitos.

As atribucións iniciais están acoutadas ao curso 2026/27, por prudencia: revisar vixencia e cambios normativos antes de estendelas. Non indican que cada módulo se imparta efectivamente en cada centro nin que exista unha vacante. A sincronización usa os tres PDF referenciados na sección anterior, verifica o curso e o formato e deduplica as coincidencias. Non atribúe modalidades, horarios ou grupos a un centro. A extracción do CSV de directorio para outras ensinanzas é supervisada e a selección do filtro e curso corresponde ao operador.
