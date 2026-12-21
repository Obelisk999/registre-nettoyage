<?php
// Exporte l'ancienne base MySQL/MariaDB en JSON (lecture seule, ne modifie rien).
// Usage : php exporter_mysql.php <dossier de l'ancienne version PHP> <fichier de sortie>
if (PHP_SAPI !== 'cli') { http_response_code(404); exit; }
if ($argc !== 3) { fwrite(STDERR, "Usage : php exporter_mysql.php <dossier PHP> <sortie.json>\n"); exit(1); }

require $argv[1] . '/classes/Database.php';
$pdo = Database::getConnection();

$journaux = $pdo->query('SELECT * FROM journaux ORDER BY id')->fetchAll();
$st = $pdo->prepare('SELECT * FROM zones_nettoyage WHERE journal_id = ? ORDER BY id');
$total = 0;
foreach ($journaux as &$j) {
    $st->execute([$j['id']]);
    $j['zones'] = $st->fetchAll();
    $total += count($j['zones']);
}
unset($j);

$json = json_encode(['journaux' => $journaux], JSON_UNESCAPED_UNICODE | JSON_PRETTY_PRINT | JSON_THROW_ON_ERROR);
if (file_put_contents($argv[2], $json) === false) { exit(1); }
echo count($journaux), " journaux et $total zones exportes dans {$argv[2]}\n";
