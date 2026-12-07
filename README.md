# CineFlow Studio — Réplication Cinéma vers Google Flow (Veo 3.1 & Omni)

Studio local permettant d'analyser n'importe quelle vidéo ou scène de film (coupes, rythme, mouvements caméra par flux optique, focales, lumière, mise en scène) et de générer des **fiches de tournage Google Flow** prêtes à copier-coller, adaptées à tes propres **Ingredients** (`@Personnage`, `@Décor`, `@Objet`).

## Démarrage Rapide

```bash
cd /Users/mac/Projects/studio
./start_studio.sh
```

Puis ouvre **http://localhost:8420** dans ton navigateur.

## Workflow en 4 Étapes

1. **Enregistre tes Ingredients** (Onglet *Mes Ingredients*) : ajoute tes personnages, décors et objets avec leur image de référence et leur *Visual DNA*.
2. **Dépose une Vidéo Source ou une URL** (Onglet *Nouvelle Vidéo Source*) : le moteur découpe automatiquement chaque plan, extrait les keyframes `Start / Mid / End`, mesure la courbe de rythme et détecte si la caméra est fixe sur trépied ou en mouvement.
3. **Enrichissement Direction Photo IA** :
   - *Gratuit via Antigravity* : clique sur **Analyser via Chat Antigravity** (ou dépose directement ta vidéo dans le chat Antigravity).
   - *Autonome via API* : renseigne une clé `GEMINI_API_KEY` dans la barre latérale et clique sur **Auto-Analyse Vision IA**.
4. **Tournage dans Google Flow** (Onglet *Table de Tournage Flow*) :
   - Sélectionne tes Ingredients dans la barre **Casting Global** et ton **Style Lock Cinéma** (ex. *Pellicule 35mm Kodak Vision3 Anamorphique*).
   - Pour chaque plan, copie le prompt **Start Frame** (pour verrouiller le cadrage dans Nano Banana / Imagen si conseillé), attache tes Ingredients, règle le **Camera Control**, copie le prompt **Veo 3.1 / Omni**, puis respecte l'instruction de **Trim** dans Scene Builder pour garder le rythme exact !
# ark-studio
