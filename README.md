# Sivaldo Davi

Site pessoal de **Sivaldo Davi**, feito com [Hugo](https://gohugo.io/) e publicado em
[sivaldodavi.com.br](https://sivaldodavi.com.br/).

O site reúne páginas sobre minha trajetória, currículo, ambiente de trabalho, hardware,
software e projetos.

## Desenvolvimento

É necessário ter o **Hugo Extended** instalado.

```bash
hugo server
```

O servidor local fica disponível em <http://localhost:1313/>. Para gerar os arquivos
estáticos de produção:

```bash
hugo --minify
```

## Docker

O `Dockerfile` gera o site com Hugo e o serve com Nginx:

```bash
docker build -t sivaldodavi-site .
docker run --rm -p 8080:80 sivaldodavi-site
```

Depois, acesse <http://localhost:8080/>.

## Estrutura

- `content/`: páginas e conteúdo do site
- `layouts/`: templates Hugo
- `assets/`: arquivos processados durante o build
- `static/`: arquivos copiados diretamente para o site publicado
