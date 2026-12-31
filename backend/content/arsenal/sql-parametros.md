---
titulo: Consultas parametrizadas por linguagem
categoria: Defesa
resumo: Como separar comando e valor em Python, Node, PHP, Java e C#.
tags: [sql, injeção, correção, banco de dados]
refs:
  - {titulo: "OWASP Query Parameterization", url: "https://cheatsheetseries.owasp.org/cheatsheets/Query_Parameterization_Cheat_Sheet.html"}
---
O marcador muda conforme a biblioteca. A ideia é sempre a mesma: o valor nunca entra no texto do comando.

```python
# sqlite3
db.execute("SELECT * FROM livros WHERE titulo = ?", (titulo,))
# psycopg (PostgreSQL)
cur.execute("SELECT * FROM livros WHERE titulo = %s", (titulo,))
```

```javascript
// node-postgres
await pool.query("SELECT * FROM livros WHERE titulo = $1", [titulo]);
```

```php
// PDO
$q = $pdo->prepare("SELECT * FROM livros WHERE titulo = :t");
$q->execute(["t" => $titulo]);
```

```java
// JDBC
PreparedStatement ps = con.prepareStatement("SELECT * FROM livros WHERE titulo = ?");
ps.setString(1, titulo);
```

:::cuidado O `%s` engana
No psycopg, `cur.execute(sql, (valor,))` é seguro: a biblioteca faz a troca. Já `cur.execute(sql % valor)` é formatação do Python e volta a misturar tudo.
:::
