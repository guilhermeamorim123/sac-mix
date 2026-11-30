---
type: config
skill: motion-sazonal
---

# Config — Motion Sazonal

## aprovacao
- destino_jid: ""            # JID do grupo/contato de aprovação (ex.: 1203...@g.us). VAZIO = não envia.
- destino_nome: "Gestão de anúncio"   # definido pelo Guilherme em 2026-11-30; ainda não aparece na bridge (desatualizada) → preencher o JID quando sincronizar
- aprovadores: []            # números (55DDDNÚMERO) cujo "APROVO" vale

## postiz
- instalado: false
- instagram_id: ""           # de `postiz integrations:list`
- horario_padrao: "19:00"    # America/Sao_Paulo

## custo
- limite_sem_perguntar_creditos: 0   # 0 = sempre mostrar custo e pedir OK antes de gerar
- plano: "Higgsfield Plus — 1000 créditos/mês, precisa durar o mês todo"
- modo_padrao: "economico"           # 1 clipe IA 720p no gancho + 2 cenas animadas localmente (~43 cr/Reels)
- modelo_video_padrao: "seedance_2_5 (omni_reference, 720p, 5s, sem áudio)"
- modelo_imagem_padrao: "gpt_image_2_6 (quality high, 2k, 9:16)"

## saida
- pasta: "motion-studio/"
