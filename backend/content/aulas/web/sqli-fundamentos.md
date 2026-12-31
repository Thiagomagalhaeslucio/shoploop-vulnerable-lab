---
titulo: Quando o texto vira comando
trilha: web
nivel: iniciante
minutos: 15
topicos: [sqli, validacao]
resumo: O que é injeção de SQL, por que acontece e por que a correção é parametrizar, não filtrar.
refs:
  - {titulo: "OWASP: prevenção de injeção de SQL", url: "https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html"}
  - {titulo: "CWE-89", url: "https://cwe.mitre.org/data/definitions/89.html"}
cartoes:
  - {frente: "Qual é a causa da injeção de SQL?", verso: "Juntar entrada do usuário ao texto do comando. O banco recebe tudo como uma instrução só e não sabe o que era dado."}
  - {frente: "Por que consulta parametrizada resolve?", verso: "O comando é compilado antes e o valor viaja separado. O valor nunca é interpretado como SQL."}
  - {frente: "O que não pode virar parâmetro?", verso: "Nome de tabela, nome de coluna e direção do ORDER BY. Para esses, use uma lista fechada de valores permitidos."}
---
Quase toda aplicação guarda dados em um banco e conversa com ele em **SQL**. Quando você busca um livro, alguém do outro lado monta uma frase como esta:

```sql
SELECT titulo, preco FROM livros WHERE titulo LIKE '%mar%'
```

A palavra `mar` veio de você. O resto veio de quem programou. A injeção de SQL nasce quando essa fronteira some.

## O que acontece

Veja uma busca escrita do jeito errado:

```python
sql = f"SELECT titulo, preco FROM livros WHERE titulo LIKE '%{termo}%'"
db.execute(sql)
```

O programador imaginou que `termo` seria sempre uma palavra. Só que o banco não recebe a intenção, recebe um texto pronto. Se o visitante digitar uma aspa simples, ela **fecha o texto antes da hora**, e o que vier depois passa a ser lido como comando.

:::exemplo O mesmo código, duas entradas
Com `mar`, o banco lê `LIKE '%mar%'`: uma busca comum.

Com `D'Ávila`, lê `LIKE '%D'` e, em seguida, `Ávila%'`, que não faz sentido. A busca quebra. Ninguém atacou nada: foi só um sobrenome.
:::

Esse detalhe importa. Uma entrada legítima que derruba a página é o primeiro sinal da falha, e costuma aparecer em chamados de suporte muito antes de aparecer em um teste.

## O que está em jogo

Quem controla parte do comando herda tudo o que **a conexão da aplicação** pode fazer. Dependendo das permissões, isso inclui ler outras tabelas, passar por um login, alterar ou apagar registros.

Por isso uma função sem importância, como a busca do catálogo, pode expor a tabela de clientes: as duas usam a mesma conexão.

## Como reconhecer

No **código**, procure SQL montado com `+`, `%`, `.format()` ou f-string. É a forma mais rápida e mais confiável de encontrar.

No **comportamento**, em um ambiente que você tem autorização para testar, compare as respostas a uma entrada normal e à mesma entrada com uma aspa. Erro 500, mensagem do banco ou mudança no resultado indicam que o texto chegou ao comando.

Nos **registros**, aspas, comentários `--` e a palavra `UNION` em parâmetros de busca merecem um olhar.

:::cuidado Só com autorização
Testar um site sem permissão é crime no Brasil (Lei 12.737/2012), mesmo sem causar dano. Os alvos daqui são fictícios e rodam no seu computador.
:::

## Como corrigir

Mande o comando e o valor **separados**:

```python
db.execute("SELECT titulo, preco FROM livros WHERE titulo LIKE ?", (f"%{termo}%",))
```

O `?` marca o lugar do valor. O banco compila o comando sem ele e só depois recebe o dado, que nunca é interpretado. `D'Ávila` volta a funcionar, e uma entrada maliciosa vira uma busca sem resultados.

Alguns trechos **não aceitam parâmetro**: nomes de tabela e coluna, e a direção da ordenação. Para eles, use uma lista fechada:

```python
COLUNAS = {"titulo": "titulo", "preco": "preco"}
ordem = COLUNAS.get(request.args.get("ordem"), "titulo")
```

:::defesa Camadas que ajudam, mas não substituem
- Conta do banco com o mínimo de permissão para aquela função.
- Erro genérico para o visitante e detalhe apenas no registro interno.
- Validação de formato: um CEP tem oito dígitos, e nada além disso precisa chegar ao banco.
:::

## O que não resolve

**Apagar aspas** quebra nomes reais e não protege campos numéricos, onde nem se usa aspa. **Esconder o erro** só deixa o problema mais silencioso. **Validar no navegador** ajuda quem usa a página, mas qualquer pessoa pode falar direto com o servidor.

:::resumo Leve com você
A causa é misturar dado e comando. A correção é separar os dois. Tudo o mais reduz o estrago ou avisa que alguém está tentando.
:::
