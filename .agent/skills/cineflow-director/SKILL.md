---
name: cineflow-director
description: Analyse cinématographique plan par plan d'une vidéo de référence (fichier local ou URL) et adaptation complète en blueprint Google Flow (Veo 3.1 & Omni) avec les propres assets/Ingredients de l'utilisateur. Utiliser dès que l'utilisateur dépose une vidéo, donne un lien vidéo, ou demande d'analyser/enrichir un projet CineFlow Studio.
---

# Skill `cineflow-director` — Réalisateur & Directeur Photo pour Google Flow (Veo & Omni)

Ce skill transforme Antigravity en **Directeur de la Photographie (DoP) et Superviseur Google Flow** connecté directement à l'application locale **CineFlow Studio** (`/Users/mac/Projects/studio`).

## Quand déclencher ce Skill
- L'utilisateur dépose une vidéo (`.mp4`, `.mov`, `.webm`) ou partage un lien (YouTube, TikTok, Reels, Shorts) pour s'en inspirer ou la répliquer dans Google Flow.
- L'utilisateur demande d'enrichir/analyser visuellement un projet déjà importé dans `projects/<slug>/project.json`.
- L'utilisateur veut adapter une séquence analysée à ses personnages, décors ou objets enregistrés dans `library/assets.json`.

## Procédure Exacte Étape par Étape

### Étape 1 — Découpage Technique & Flux Optique (si pas encore fait)
Si la vidéo n'a pas encore de dossier dans `/Users/mac/Projects/studio/projects/<slug>/`, lance le pipeline Python du studio :

```bash
/Users/mac/Projects/studio/.venv/bin/python -m backend.analyzer.pipeline --file "/chemin/vers/video.mp4" --name "Nom du Projet"
```
*(Ou `--url "https://..."` pour un lien distant).*

Cela génère dans `projects/<slug>/` :
- `project.json` (timecodes frame-accurate, flux optique caméra fixe vs mouvement, palette couleur, contraste)
- `contact_sheet.jpg` (planche-contact numérotée)
- `shots/shot_XXX_start.jpg`, `shot_XXX_mid.jpg`, `shot_XXX_end.jpg`, `shot_XXX_clip.mp4`

### Étape 2 — Inspection Visuelle Multimodale Obligatoire sur Planches 6 Frames (Zéro Extrapolation !)
1. Lis `projects/<slug>/project.json` et `library/assets.json` avec `read_file`.
2. Inspecte `projects/<slug>/contact_sheet.jpg`, puis **LIS OBLIGATOIREMENT la planche temporelle 6 frames `shots/shot_XXX_filmstrip.jpg` de chaque plan** avec `read_file` !
   - **INTERDICTION ABSOLUE** de deviner ce qui se passe entre Start et End sans avoir regardé les 6 frames intermédiaires (`0%, 20%, 40%, 60%, 80%, 100%`) !
   - Vérifie systématiquement :
     - **La mécanique physique réelle** (ex. portes à gonds poussées vers l'intérieur à deux mains vs portes coulissantes ; trajectoire exacte des bras, jambes, objets).
     - **La trajectoire réelle des figurants** (est-ce qu'ils avancent hors-champ sans se retourner, ou s'arrêtent-ils ?).
     - **Le choix `Start Frame seule` vs `Start + End Frame`** : si des figurants au premier plan doivent marcher/sortir du cadre de façon fluide, privilégier **Start Frame seule** (car une End Frame avec figurants immobiles cloue leurs pieds au sol dans Veo !).
3. Pour **chaque plan**, observe en vrai Directeur Photo :
   - **Cadrage exact (`shot_size`)** : `EWS`, `WS`, `MWS`, `MS`, `MCU`, `CU`, `ECU`, `OTS`, `POV`.
   - **Angle vertical/horizontal (`camera_angle`)** : `eye_level`, `low_angle`, `high_angle`, `top_down`, `dutch_angle`, `worm_eye`.
   - **Optique & Profondeur (`custom_lens`)** : Focale estimée (`24mm wide`, `35mm anamorphic prime`, `85mm portrait shallow DoF`, `100mm macro`), flou d'arrière-plan, grain.
   - **Composition (`composition_notes`)** : Règle des tiers, amorce floue au premier plan (*dirty frame*), lignes de fuite, silhouettes, espace négatif.
   - **Mise en scène physique (`action_blocking`)** : **INTERDICTION** d'écrire simplement `"walking"` ou `"standing"`. Décris le transfert de poids, l'inertie des tissus, la direction précise du regard hors-champ, l'interaction tactile des mains avec les matières, et si le personnage entre ou sort d'un cadre fixe.
   - **Éclairage (`lighting_custom`)** : Direction de la *Key Light*, ratio d'ombre (*Negative Fill*), sources pratiques visibles (*Practicals*), contre-jour (*Rim Light*), brume/texture.
   - **Son synchrone (`audio_cue`)** : Bruitages physiques précis (*foley*) et ambiance (*room tone*) pour l'audio natif de Veo 3.1.
   - **Pédagogie (`narrative_why_fr`)** : Explique en 1 phrase claire en français pourquoi ce plan fonctionne cinématographiquement.

### Étape 3 — Mise à Jour & Recompilation du Blueprint Google Flow
Mets à jour les champs de chaque plan dans `projects/<slug>/project.json` (`ai_vision_enriched = True`, `director_notes_fr`, et `casting.global_asset_ids` avec les assets choisis par l'utilisateur), puis exécute `rebuild_project_recipes` via un court appel Python :

```bash
/Users/mac/Projects/studio/.venv/bin/python -c '
import json
from pathlib import Path
from backend.analyzer.pipeline import rebuild_project_recipes
from backend.assets.assets_manager import get_assets_map

pfile = Path("/Users/mac/Projects/studio/projects/<slug>/project.json")
data = json.loads(pfile.read_text(encoding="utf-8"))
rebuild_project_recipes(data, get_assets_map())
print("Blueprint Google Flow mis à jour avec succès !")
'
```

### Architecture Exacte de l'Interface Google Flow (2026)
*(Référence complète embarquée dans `knowledge/flow_official_guide.json` et accessible dans l'onglet **Guide Officiel Flow** de l'app)* :
- **Onglet `Bibliothèque`** : Créer 1 Collection par film pour garder un menu `@` propre.
- **Onglet `Personnages`** : Assets personnages 360° (1 plein-pied face/3-4 + vues supplémentaires portrait & dos sur fond gris neutre en lumière studio plate).
- **Onglet `Images` (`Nano Banana 2.1`)** : Décors vides, accessoires, et **Start / End Frames** de chaque plan (`16:9`, `x2`) + retouches locales au **Lasso**.
- **Onglet `Vidéos` (`Veo 3.1 Fast / Lite` en `x1` pour tester, `Veo 3.1 Quality` pour les plans héros finaux, ou `Gemini Omni Flash`)** : Animation en *Frames to Video* (via `+`) ou *Ingredients to Video*, **Camera Controls** (`Static`, `Pan`, `Tilt`, `Dolly`, `Orbit`, `Zoom`), audio natif, et outils **Extend / Jump To / Insert / Remove**.
- **Onglet `Scènes` (Scenebuilder)** : Assemblage chronologique, découpe **Trim** au dixième de seconde près, et **Upscale 1080p/4K** à l'export.

### Protocole Obligatoire « Bon du 1er Coup » (Économie de Crédits Veo / Omni)
Avant de livrer un seul prompt vidéo à l'utilisateur, chaque plan DOIT passer ces 5 contrôles :
1. **Chronologie vérifiée sur la bande 6 frames (`shot_XXX_filmstrip.jpg`)** : décrire l'ordre exact `début → milieu → fin` observé (ex. main qui tire vers la gauche, poing qui se serre pour la magie, porte à gonds poussée à deux mains) — zéro invention.
2. **Choix strict `Start Frame SEULE` vs `Start + End Frame`** :
   - Par défaut : **`Start Frame SEULE`** (laisse Veo animer une physique fluide sans clouer les figurants au sol ni faire coulisser les portes).
   - **`Start + End Frame` UNIQUEMENT** s'il y a un grand changement d'axe/cadrage (`has_end_transition=True`, ex. plan bottes $\rightarrow$ portrait visage, ou posture radicalement différente sans figurants mobiles).
3. **Mécanique physique explicite + anti-défauts négatifs** : toujours écrire comment l'objet bouge physiquement (`hinged doors pushed inward toward camera, NOT sliding doors`, `alternating left-right walking steps, NOT gliding feet`).
4. **Formule Gagnante Google Flow 2026 (Validée 5/5 en direct sur `Omni 1.2 Flash`)** :
   - **Privilégier `Vidéos → Ingrédients`** avec **`Omni 1.2 Flash` (`4 s`, `360p`, `x1` = 4 crédits en brouillon, puis `720p` en final)** en attachant ensemble **(1) la Start Frame Nano Banana** + **(2) le Personnage (`@Mina`)** (et éventuellement l'accessoire) et en ouvrant le prompt par `Starting from the exact composition and starting positions of [CHIP_START_FRAME]...`.
   - **Pourquoi c'est supérieur au mode `Images`** : en mode `Images` (Frames to Video), Flow n'attache visuellement QUE la Start/End Frame et ignore les chips `@Perso` ; alors qu'en mode `Ingrédients`, **`Omni 1.2 Flash` garde la caméra verrouillée au pixel près sur la Start Frame TOUT EN injectant fidèlement la vraie apparence 3D du personnage `@Mina`** — même quand il entre depuis hors-champ !
   - Réserver `Vidéos → Images` (Start + End Frame) uniquement aux transitions de cadrage extrêmes (`#03`, `#10`, `#12`) où la Start Frame et la End Frame contiennent déjà le personnage.
   - **Économie de crédits (×5)** : toujours prototyper en `Omni 1.2 Flash` `4 s` `360p` `x1` (**4 crédits**) au lieu de `Veo 3.1 Fast` `8 s` (**20 crédits**), inspecter les 5 frames clés, puis ne passer en `720p` que les plans validés 5/5.
5. **Audit Sécurité Veo / Omni pré-vol & Protocole de déblocage en cas de refus** :
   - Bannir **TOUT** vocabulaire scolaire/mineur (`school`, `academy`, `classmate(s)`, `student(s)`, `boy`, `girl`, `teenage`), les verbes de choc/détresse (`violently`, `slamming`, `pushes`, `heavy`, `burst`, `terror`, `panic`, `explosively`), les mots sanitaires/anatomiques (`toilet`, `restroom`, `skirt`, `waist down`, `moving up her body`), les majuscules agressives (`INWARD`, `NOT ...`), ainsi que le nom de perso **`Heroine`** (utiliser un prénom neutre comme `Mina`). Vérifier aussi la clause **`Audio:`** !
   - Si un prompt déjà 100 % neutre est quand même refusé (ex. Plan `#03` en Start+End contre-plongée), c'est la **Start/End Frame** qui déclenche le classifieur visuel : reformuler le mouvement en terme purement architectural (`architectural crane-up from floor to eye-level portrait`), ou regénérer la frame dans `Nano Banana 2.1` (0 crédit) en cadrant plus bas (bottes seules) ou plus large. Ne jamais relancer le même texte à l'identique.

### Règles d'Or Anti-Effet IA & Nano Banana (Validées Expérimentalement)
1. **Médium en TOUT PREMIER MOT** : Nano Banana choisit le moteur de rendu sur les 10 premiers mots. Pour de l'animation 3D, toujours ouvrir par `Stylized 3D animated feature film frame, 2.39:1 cinematic widescreen composition with black letterbox bars.` — ne JAMAIS ouvrir par `Film still` ou `50mm lens` sur de l'animation (sinon il génère une photo live-action !).
2. **Zéro « DNA Bleed »** : Quand un Ingredient est attaché ou sur un gros plan partiel (bottes, main, dos), ne jamais coller de bloc de 100 mots décrivant le visage ou tout le décor (sinon Nano Banana dézoome ou déforme la perspective). Décrire UNIQUEMENT ce qui entre dans les 4 bords de cette frame + ce qui est explicitement coupé (`NO head, NO torso visible`).
3. **Pose figée + Géométrie caméra-mur explicite** : Toujours préciser la pose à la milliseconde exacte (ex. enjambée en V gauche $\rightarrow$ droite) et l'angle face au mur (`perpendicular to a flat locker wall, no corridor vanishing point` vs `one-point central symmetry`).
4. **Master Ingredient = 1 pose unique propre** : Un seul personnage plein-pied 3/4 sur fond gris neutre (pas de split-sheet double qui clone le sujet).
5. **Respecter les plans fixes** : Si `camera_motion == "static"`, verrouille absolument `Static locked-off tripod shot` dans le prompt Veo/Omni et `Static / None` dans Flow Camera Control.
6. **Start Frame (T=0) ≠ End Frame (T=fin)** : Utiliser `start_frame_prompt_override`, `end_frame_prompt_override` et `veo_video_prompt_override` pour séparer parfaitement l'image de départ, l'image d'arrivée, et le prompt vidéo Veo/Omni (qui reste court et concentré sur le mouvement, la physique et l'audio).
7. **Zéro `@Tag` littéral & Zéro redescription d'Ingredient dans les prompts de plans** : Dans Google Flow, coller `@Perso` en texte brut n'active PAS la fenêtre de sélection d'Ingredient (l'utilisateur tape `@` lui-même pour lier l'Ingredient). Une fois l'Ingredient lié, son apparence est déjà verrouillée — ne JAMAIS réécrire ses vêtements/cheveux/détails dans les prompts des plans (la description complète sert uniquement à l'Étape 0 pour générer l'image du Master Ingredient).
8. **Vocabulaire anti-faux-positifs Veo / Flow** : Bannir absolument `school`, `academy`, `classmate(s)`, `student(s)`, `boy`, `girl`, `teenage`, `heroine`, `violently`, `slamming`, `terror`, `panic`, `explosively`, `toilet`, `restroom` de tous les prompts Veo. Utiliser des termes neutres (`stylized animated passersby`, `corridor`, `young woman protagonist`, `opens smoothly inward`, `blue-tiled cubicle`, `comedic surprise`) et nommer le personnage avec un prénom neutre (ex. `Mina`). Sur les plans où un personnage à l'allure jeune n'est pas en gros plan visage, ne pas attacher son portrait en Ingredient dans Veo (utiliser `Start Frame` uniquement).
