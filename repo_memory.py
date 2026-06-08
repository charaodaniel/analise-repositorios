import os
import re
from github import Github, GithubException
from openai import OpenAI
from dotenv import load_dotenv
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table
from rich.panel import Panel
from datetime import datetime
from collections import Counter

# Carrega variáveis de ambiente
load_dotenv('config.env')

# Configuração das APIs
GITHUB_TOKEN = os.getenv('GITHUB_TOKEN')
DEEPSEEK_API_KEY = os.getenv('DEEPSEEK_API_KEY')

# Inicializa clientes
g = Github(GITHUB_TOKEN)
deepseek_client = OpenAI(
    api_key=DEEPSEEK_API_KEY,
    base_url="https://api.deepseek.com"
)
console = Console()

# Extensões de arquivos de código para analisar
CODE_EXTENSIONS = {
    '.py': 'Python',
    '.js': 'JavaScript',
    '.ts': 'TypeScript',
    '.java': 'Java',
    '.go': 'Go',
    '.rs': 'Rust',
    '.cpp': 'C++',
    '.c': 'C',
    '.h': 'C/C++ Header',
    '.cs': 'C#',
    '.php': 'PHP',
    '.rb': 'Ruby',
    '.swift': 'Swift',
    '.kt': 'Kotlin',
    '.scala': 'Scala',
    '.html': 'HTML',
    '.css': 'CSS',
    '.json': 'JSON (config)',
    '.yaml': 'YAML (config)',
    '.yml': 'YAML (config)',
    '.toml': 'TOML (config)',
    '.sh': 'Shell Script',
    '.sql': 'SQL'
}

# Arquivos/pastas para ignorar
IGNORE_PATHS = [
    'node_modules', '__pycache__', '.git', 'dist', 'build',
    'venv', 'env', '.venv', 'vendor', 'target', 'out',
    'migrations', '.idea', '.vscode', '.pytest_cache'
]

def get_user_repos():
    """Busca todos os repositórios do usuário"""
    console.print("\n[bold cyan]🔍 Buscando seus repositórios...[/]")
    
    user = g.get_user()
    repos = []
    
    for repo in user.get_repos():
        repos.append({
            'name': repo.full_name,
            'description': repo.description or "Sem descrição",
            'url': repo.html_url,
            'language': repo.language or "Não detectada",
            'size': repo.size,
            'updated_at': repo.updated_at,
            'stars': repo.stargazers_count,
            'forks': repo.forks_count
        })
    
    console.print(f"[green]✅ Encontrados {len(repos)} repositórios[/]")
    return repos

def get_file_content(repo, file_path):
    """Obtém conteúdo de um arquivo do repositório"""
    try:
        file_content = repo.get_contents(file_path)
        if file_content.size < 50000:
            return file_content.decoded_content.decode('utf-8', errors='ignore')
        return None
    except:
        return None

def find_code_files(repo, path="", depth=0, max_depth=3, max_files=10):
    """Encontra arquivos de código relevantes"""
    if depth > max_depth:
        return []
    
    code_files = []
    
    try:
        contents = repo.get_contents(path)
        
        for item in contents:
            if any(ignore in item.path.split('/') for ignore in IGNORE_PATHS):
                continue
            
            if item.type == "dir" and depth < max_depth:
                code_files.extend(find_code_files(repo, item.path, depth + 1, max_depth, max_files))
                
            elif item.type == "file":
                ext = os.path.splitext(item.name)[1].lower()
                if ext in CODE_EXTENSIONS and item.size < 50000:
                    priority = 0
                    if item.name in ['main.py', 'index.js', 'app.py', 'main.go', 'Main.java']:
                        priority = 1
                    elif 'test' not in item.name.lower():
                        priority = 2
                    else:
                        priority = 3
                    
                    code_files.append({
                        'path': item.path,
                        'name': item.name,
                        'size': item.size,
                        'priority': priority,
                        'ext': ext
                    })
                    
        code_files.sort(key=lambda x: x['priority'])
        return code_files[:max_files]
        
    except GithubException:
        return []

def extract_code_structure(code_content, file_name):
    """Extrai estrutura básica do código"""
    lines = code_content.split('\n')[:200]
    
    structure = {
        'classes': [],
        'functions': [],
        'imports': [],
        'main_blocks': []
    }
    
    class_patterns = [
        r'class\s+(\w+)',
        r'function\s+(\w+)\s*\(',
        r'def\s+(\w+)\s*\(',
        r'func\s+(\w+)\s*\(',
        r'pub\s+fn\s+(\w+)',
    ]
    
    func_patterns = [
        r'def\s+(\w+)\s*\(',
        r'function\s+(\w+)\s*\(',
        r'(\w+)\s*\([^)]*\)\s*{',
        r'func\s+(\w+)\s*\(',
        r'fn\s+(\w+)\s*\(',
    ]
    
    import_patterns = [
        r'^(?:import|from)\s+([\w\.]+)',
        r'^(?:import|require)\s*\(?[\'"]([^\'"]+)',
        r'^#include\s+[<"]([^>"]+)',
        r'^package\s+([\w\.]+)',
    ]
    
    for line in lines:
        line = line.strip()
        
        for pattern in class_patterns:
            match = re.search(pattern, line)
            if match and match.group(1) not in structure['classes']:
                structure['classes'].append(match.group(1))
                break
        
        for pattern in func_patterns:
            match = re.search(pattern, line)
            if match and match.group(1) not in structure['functions']:
                if not line.startswith('//') and not line.startswith('#'):
                    structure['functions'].append(match.group(1))
                break
        
        for pattern in import_patterns:
            match = re.search(pattern, line, re.IGNORECASE)
            if match and match.group(1) not in structure['imports']:
                structure['imports'].append(match.group(1))
                break
    
    structure['classes'] = structure['classes'][:10]
    structure['functions'] = structure['functions'][:10]
    structure['imports'] = structure['imports'][:15]
    
    return structure

def analyze_repository(repo_full_name):
    """Analisa um repositório completo"""
    console.print(f"   📂 Lendo repositório...")
    repo = g.get_repo(repo_full_name)
    
    info = {
        'name': repo_full_name,
        'description': repo.description or "Sem descrição",
        'topics': repo.get_topics(),
        'language': repo.language,
        'size_kb': repo.size,
        'created_at': repo.created_at,
        'updated_at': repo.updated_at,
        'stars': repo.stargazers_count,
        'forks': repo.forks_count,
        'readme': "",
        'code_analysis': []
    }
    
    # Tenta pegar README
    try:
        readme = repo.get_readme().decoded_content.decode('utf-8', errors='ignore')
        info['readme'] = readme
        if len(readme) > 200:
            console.print(f"   ✅ README encontrado e com conteúdo")
            return info
        else:
            console.print(f"   ⚠️  README vazio/pequeno ({len(readme)} chars)")
    except:
        console.print(f"   ❌ README não encontrado")
        info['readme'] = ""
    
    # README insuficiente - busca código
    console.print(f"   🔍 README insuficiente. Buscando código fonte...")
    
    code_files = find_code_files(repo, max_depth=2, max_files=8)
    console.print(f"   📁 Encontrados {len(code_files)} arquivos de código relevantes")
    
    for cf in code_files:
        content = get_file_content(repo, cf['path'])
        if content:
            structure = extract_code_structure(content, cf['name'])
            info['code_analysis'].append({
                'path': cf['path'],
                'name': cf['name'],
                'content': content[:3000],
                'structure': structure
            })
    
    return info

def analyze_with_deepseek(repo_info):
    """Usa DeepSeek para gerar contexto sobre o repositório"""
    
    if repo_info['readme'] and len(repo_info['readme']) > 200:
        prompt = f"""
        Analise este repositório GitHub e me dê uma DESCRIÇÃO CLARA E CONCISA do projeto.
        
        Informações:
        - Nome: {repo_info['name']}
        - Descrição oficial: {repo_info['description']}
        - Linguagem principal: {repo_info['language']}
        - Topics: {', '.join(repo_info['topics']) if repo_info['topics'] else 'nenhum'}
        
        README do projeto:
        {repo_info['readme'][:3000]}
        
        Responda EM PORTUGUÊS com uma descrição de no máximo 4 linhas explicando:
        1. O que este projeto faz (propósito principal)
        2. Tecnologias/linguagens principais
        3. Se é uma aplicação, biblioteca, CLI, API, etc
        """
    else:
        code_context = ""
        if repo_info['code_analysis']:
            for sample in repo_info['code_analysis'][:3]:
                code_context += f"\n### Arquivo: {sample['path']}\n"
                if sample['structure']['classes']:
                    code_context += f"Classes: {', '.join(sample['structure']['classes'])}\n"
                if sample['structure']['functions']:
                    code_context += f"Funções principais: {', '.join(sample['structure']['functions'])}\n"
                if sample['structure']['imports']:
                    code_context += f"Dependências: {', '.join(sample['structure']['imports'][:10])}\n"
                code_context += f"\nTrecho do código:\n{sample['content'][:1000]}\n---\n"
        
        prompt = f"""
        Este repositório GitHub tem README vazio ou muito limitado. Analise o CÓDIGO FONTE.
        
        Informações:
        - Nome: {repo_info['name']}
        - Descrição: {repo_info['description']}
        - Linguagem: {repo_info['language']}
        
        CÓDIGO:
        {code_context}
        
        Responda EM PORTUGUÊS:
        1. **PROPÓSITO** (1 linha)
        2. **TIPO** (API, CLI, biblioteca, script, etc)
        3. **PRINCIPAIS FUNÇÕES** (2-3 ações)
        4. **COMO USAR** (palpite baseado no código)
        """
    
    try:
        response = deepseek_client.chat.completions.create(
            model="deepseek-v4-flash",
            messages=[
                {"role": "system", "content": "Você é um engenheiro de software especializado em análise de código."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            max_tokens=600
        )
        
        return response.choices[0].message.content
        
    except Exception as e:
        return f"❌ Erro na análise: {str(e)}"

def main():
    console.print(Panel.fit("🧠 REPOSITORY MEMORY RECALL", style="bold blue"))
    
    repos = get_user_repos()
    
    if not repos:
        console.print("[red]❌ Nenhum repositório encontrado![/]")
        return
    
    console.print(f"\n[bold cyan]🔬 Analisando primeiros 3 repositórios como exemplo...[/]\n")
    
    all_analyses = []
    
    for idx, repo in enumerate(repos[:3], 1):
        console.print(f"\n[bold yellow]📊 [{idx}/3] {repo['name']}[/]")
        
        repo_info = analyze_repository(repo['name'])
        analysis = analyze_with_deepseek(repo_info)
        
        method = "📖 README" if repo_info['readme'] and len(repo_info['readme']) > 200 else "💻 Código fonte"
        
        all_analyses.append({
            'repo_name': repo['name'],
            'repo_url': repo['url'],
            'analysis': analysis,
            'stars': repo['stars'],
            'forks': repo['forks'],
            'updated_at': repo['updated_at'].date(),
            'method': method
        })
        
        console.print(f"   {method} → Análise concluída")
        console.print(Panel(analysis[:300] + "...", title="Preview", border_style="green"))
    
    # Salvar resultado
    output_file = f"memoria_projetos_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    
    content = f"""# 🧠 Memória de Projetos - Análise Inteligente

> Gerado em: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
> Total analisado: {len(all_analyses)}

"""
    
    for analysis in all_analyses:
        content += f"""
## 📁 {analysis['repo_name']}

**🔗:** {analysis['repo_url']}  
**⭐:** {analysis['stars']} | **🍴:** {analysis['forks']}

### 📝 Descrição:

{analysis['analysis']}

---
"""
    
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(content)
    
    console.print(f"\n[bold green]✅ Análise concluída![/]")
    console.print(f"📄 Arquivo: {output_file}")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n[yellow]⚠️ Interrompido[/]")
    except Exception as e:
        console.print(f"\n[red]❌ Erro: {str(e)}[/]")
