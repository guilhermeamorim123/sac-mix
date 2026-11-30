# Prompt Mestre — Motion Sazonal de Produto

Evolução do motor de prompts do Mix Foco (`docs/mixfoco/image-prompt-engine.md`) para **vídeo**.
A lógica é a mesma: modo escolhido antes, prompt em blocos fixos, vocabulário técnico, estilo descrito (nunca nomeado), bloco [AVOID] sempre, foto real como referência, uma correção por vez.

Prompts saem **em inglês** (os modelos rendem mais). Explicação para o Guilherme sai em português.

---

## Estrutura de um Reels de 15 s (o "esqueleto")

| Tempo | Função | Cena | Regra |
|---|---|---|---|
| 0–2 s | **Gancho** | Produto entra/aparece com o efeito-assinatura do tema (neve caindo, fogos abrindo, confete explodindo, faixa preta rasgando) | Movimento forte no 1º segundo. Produto já visível no frame 1. |
| 2–6 s | **Desejo** | Close no diferencial (textura, botão, acabamento) em cenário do tema | Câmera lenta, luz que "passeia" pelo produto |
| 6–11 s | **Contexto** | Produto no uso/presente (embrulho, mesa de ceia, festa, unboxing) | Mostra para quem é / por que comprar agora |
| 11–15 s | **Chamada** | Produto herói centralizado, fundo do tema, espaço para texto + CTA | Últimos 2 s estáveis (vira capa e loop) |

Pacote "+ cortes": cada cena vira um corte de 6 s independente (gancho + produto + CTA).

---

## §A — Prompt de KEYFRAME (imagem, edição a partir da foto real)

Sempre anexe a foto real como referência de produto. Blocos nesta ordem:

```
[PRODUCT LOCK]
The exact product from the reference image: <descrição objetiva — tipo, material, cor exata, logo e onde fica, botões/detalhes>. Keep shape, proportions, colors, logo and label IDENTICAL to the reference. Do not redesign, recolor, add or remove any part.

[SCENE — <TEMA>]
<cenário do tema com 3 a 5 objetos de apoio que contam a história; tirar de temas.md → "cenário">

[COMPOSITION]
Vertical 9:16 frame. <ângulo de câmera>, product as the hero occupying ~45–60% of frame height, placed <centro / terço>, <para cena de chamada: calm uniform area in the upper third that is part of the scene (sky, bokeh, wall)>.

[LIGHTING]
<direção> + <qualidade> + <Kelvin do tema> + <comportamento da sombra>. <luz prática do tema: string lights, sparkler glow, neon, etc.>

[LENS & CAMERA]
<lente> , <abertura>, focus tack-sharp on the product <logo/detalhe>, background <desfoque>.

[MATERIALS & TEXTURE]
<superfície do produto>, <reflexos>, <microdetalhes>.

[COLOR PALETTE — <TEMA>]
<2–3 tons nomeados de temas.md>, <contraste>. Product keeps its own original colors.

[STYLE]
<estética descrita em palavras concretas — de temas.md → "clima">. Commercial product advertising, photorealistic.

[QUALITY]
tack-sharp, hyper-detailed, photorealistic, commercial-grade.

[AVOID]
<bloco base do Passo 5 do image-prompt-engine> + no altered logo, no extra buttons, no changed product color, no text, no letters, no numbers, no price tags, no watermark + <proibidos do tema e da marca>.

aspect ratio: 9:16
```

## §B — Prompt de VÍDEO (image-to-video, a partir do keyframe aprovado)

Prompt de vídeo é **curto e físico**: só o que se move, como e quanto. Nada de redescrever a cena (o keyframe já é a cena).

```
[CAMERA]
<um único movimento: slow push-in / slow orbit 15° left / gentle crane down / static locked-off / slow dolly-out reveal>, smooth, <velocidade do tema>.

[PRODUCT]
The product stays rigid and unchanged: no morphing, no bending, no logo change, no added parts. It may only <rotate slowly up to 20° / stay still / be lit by moving light>.

[ENVIRONMENT MOTION — <TEMA>]
<efeito do tema: snow falling softly / golden sparks drifting / confetti bursting then floating down / black backdrop tearing to reveal / bokeh lights twinkling>, <intensidade>.

[LIGHT MOTION]
<light sweep across the product surface from left to right / warm flicker of practical lights / pulsing neon>.

[PACE]
<duração>s, <ritmo do tema: calm and elegant / energetic / punchy>. Last 1s settles to a stable frame.

[AVOID]
no product deformation, no melting, no extra objects appearing on the product, no text, no hands unless in the keyframe, no camera shake, no flicker, no sudden cuts, no morphing between objects.
```

Regras:
- **Um** movimento de câmera por clipe. Dois movimentos = produto deformando.
- Giro do produto no máximo ~20°. Produto girando 360° deforma o logo na maioria dos modelos.
- Clipe de 5 s rende mais que um de 10 s. Monte os 15 s com 3 clipes curtos.
- Mãos/pessoas só se o keyframe já tiver e o Guilherme pediu.

## §C — Montagem (ffmpeg)

Nesta máquina o ffmpeg **não está no PATH**: use o binário do imageio-ffmpeg —
`FF=$(python -c "import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())")` e chame `"$FF"` no lugar de `ffmpeg`.

```
# normalizar cada clipe para 1080x1920 30fps
ffmpeg -i clip1.mp4 -vf "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30" -an -c:v libx264 -crf 18 -pix_fmt yuv420p c1.mp4

# corte com duração exata
ffmpeg -ss 0 -t 2.0 -i c1.mp4 -c:v libx264 -crf 18 s1.mp4

# transição (xfade) entre cenas — tipo vem do tema: fade, fadewhite, slideup, circleopen, pixelize, wipeleft
ffmpeg -i s1.mp4 -i s2.mp4 -filter_complex "xfade=transition=<tipo>:duration=0.3:offset=<dur_s1-0.3>" out.mp4

# texto de tela (fonte real do tema/marca), dentro da área segura
ffmpeg -i out.mp4 -vf "drawtext=fontfile=<fonte.ttf>:text='<TEXTO>':fontsize=96:fontcolor=<cor>:x=(w-tw)/2:y=300:enable='between(t,11,15)'" final.mp4
```
- Área segura do Reels: deixe livres 250 px do topo e 420 px da base (UI do app).
- Para animação de texto mais rica (entrada com easing, contagem regressiva da Black Friday), renderize os quadros de texto com Pillow e sobreponha com `overlay`.
- Capa: `ffmpeg -ss 14 -i final.mp4 -frames:v 1 capa.jpg` + título.
- Verificação final obrigatória: `ffprobe` (duração, 1080x1920, 30 fps) e 6 frames extraídos conferidos (produto íntegro, texto legível e fora da área de UI).

## §D — Legenda do Instagram

```
<gancho em 1 linha, com emoji do tema>
<benefício principal em 1–2 linhas, sem prometer o que não foi informado>
<oferta/condição EXATA que o Guilherme passou — ou omitir>
<CTA: link na bio / chama no direct / garanta o seu>
.
<5–8 hashtags: 2 da marca, 2 do produto, 2–4 do tema>
```

## §E — Correções prontas (uma por vez)

| Defeito | Correção no prompt |
|---|---|
| Logo mudou/borrou | Volte ao keyframe; reforce [PRODUCT LOCK]; reduza movimento do produto para "stays still". |
| Produto derreteu no vídeo | Câmera `static locked-off`, só efeito de ambiente se move; clipe de 5 s. |
| Efeito do tema cobriu o produto | "particles stay behind and around the product, never in front of the logo". |
| Ficou genérico / banco de imagem | Adicione 1 detalhe de história do tema (laço desfeito, taça pela metade, serpentina no chão). |
| Cor do tema contaminou o produto | "theme colors only in background and props; product keeps original colors under neutral key light 5500K". |
| Ritmo lento demais | Encurte cenas para 1,5–2 s e troque transição por corte seco. |
