<?php

/**
 * Version-agnostic bootstrap script for Pterodactyl Panel v1.15.x and v2.0.x.
 *
 * Reads configuration from environment variables (never CLI args) and outputs
 * a single JSON payload prefixed with __PYDACTYL_BOOTSTRAP_JSON__ so the test
 * harness can discover the detected Panel version, generated API keys, and
 * seeded resource identifiers.
 */

require '/app/vendor/autoload.php';
$app = require '/app/bootstrap/app.php';
$app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();

use Illuminate\Support\Facades\Artisan;
use Illuminate\Support\Facades\Crypt;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Hash;
use Illuminate\Support\Facades\Schema;
use Illuminate\Support\Str;
use Pterodactyl\Models\Allocation;
use Pterodactyl\Models\ApiKey;
use Pterodactyl\Models\Egg;
use Pterodactyl\Models\Location;
use Pterodactyl\Models\Node;
use Pterodactyl\Models\Server;
use Pterodactyl\Models\ServerVariable;
use Pterodactyl\Models\User;
use Pterodactyl\Services\Acl\Api\AdminAcl;

$email = getenv('ITEST_ADMIN_EMAIL') ?: 'itest-admin@example.invalid';
$username = getenv('ITEST_ADMIN_USERNAME') ?: 'itestadmin';
$password = getenv('ITEST_ADMIN_PASSWORD');
if (!$password) {
    fwrite(STDERR, "ITEST_ADMIN_PASSWORD must be provided via environment.\n");
    exit(1);
}
$seedServer = (getenv('ITEST_SEED_SERVER') ?: '1') === '1';

// 1. Create or reuse admin user.
$user = User::query()->where('email', $email)->first();
if ($user === null) {
    $user = new User();
    $user->uuid = (string) Str::uuid();
    $user->username = $username;
    $user->email = $email;
    $user->name_first = 'Integration';
    $user->name_last = 'Admin';
    $user->password = Hash::make($password);
    $user->root_admin = true;
    $user->language = 'en';
    $user->save();
}

// 2. Create Application API key with full read/write permissions across all ACL resources.
$rawAppToken = Str::random(ApiKey::KEY_LENGTH);
$appKey = new ApiKey();
$appKey->user_id = $user->id;
$appKey->key_type = ApiKey::TYPE_APPLICATION;
$appKey->identifier = ApiKey::generateTokenIdentifier(ApiKey::TYPE_APPLICATION);
$appKey->token = encrypt($rawAppToken);
$appKey->memo = 'pydactyl integration test application key';
$appKey->allowed_ips = [];
foreach (AdminAcl::getResourceList() as $resource) {
    $appKey->setAttribute(
        AdminAcl::COLUMN_IDENTIFIER . $resource,
        AdminAcl::READ | AdminAcl::WRITE
    );
}
$appKey->save();
$fullAppKey = $appKey->identifier . $rawAppToken;

// 3. Create Client (Account) API key for the same admin user.
$rawClientToken = Str::random(ApiKey::KEY_LENGTH);
$clientKey = new ApiKey();
$clientKey->user_id = $user->id;
$clientKey->key_type = ApiKey::TYPE_ACCOUNT;
$clientKey->identifier = ApiKey::generateTokenIdentifier(ApiKey::TYPE_ACCOUNT);
$clientKey->token = encrypt($rawClientToken);
$clientKey->memo = 'pydactyl integration test client key';
$clientKey->allowed_ips = [];
$clientKey->save();
$fullClientKey = $clientKey->identifier . $rawClientToken;

$seed = null;

// 4. Optionally seed a Location, Node, Allocations, and Server row in DB so
//    server-scoped Application & Client API endpoints can be exercised without Wings.
if ($seedServer) {
    // Enable client auto-allocation so network.assign_allocation() can be tested.
    if (Schema::hasTable('settings')) {
        $autoAllocSettings = [
            'settings::pterodactyl:client_features:allocations:enabled' => 'true',
            'settings::pterodactyl:client_features:allocations:range_start' => '25565',
            'settings::pterodactyl:client_features:allocations:range_end' => '25600',
        ];
        foreach ($autoAllocSettings as $k => $v) {
            DB::table('settings')->updateOrInsert(['key' => $k], ['value' => $v]);
        }
        try {
            Artisan::call('cache:clear');
        } catch (\Throwable $e) {
            // Non-fatal if cache is empty.
        }
    }

    $location = Location::query()->where('short', 'itest.seed')->first();
    if ($location === null) {
        $location = new Location();
        $location->short = 'itest.seed';
        $location->long = 'Integration Test Seed Location';
        $location->save();
    }

    $node = Node::query()->where('name', 'itest-seed-node')->first();
    if ($node === null) {
        $node = new Node();
        $node->uuid = (string) Str::uuid();
        $node->public = true;
        $node->name = 'itest-seed-node';
        $node->description = 'Seeded node for pydactyl integration tests';
        $node->location_id = $location->id;
        $node->fqdn = 'node.itest.example.invalid';
        $node->scheme = 'http';
        $node->behind_proxy = false;
        $node->maintenance_mode = false;
        $node->memory = 4096;
        $node->memory_overallocate = 0;
        $node->disk = 20480;
        $node->disk_overallocate = 0;
        $node->upload_size = 100;
        $node->daemon_token_id = Str::random(Node::DAEMON_TOKEN_ID_LENGTH);
        $node->daemon_token = Crypt::encrypt(Str::random(Node::DAEMON_TOKEN_LENGTH));
        $node->daemonListen = 8080;
        $node->daemonSFTP = 2022;
        $node->daemonBase = '/var/lib/pterodactyl/volumes';
        $node->save();
    }

    $ports = [25565, 25566, 25567];
    $allocations = [];
    foreach ($ports as $port) {
        $alloc = Allocation::query()
            ->where('node_id', $node->id)
            ->where('ip', '127.0.0.1')
            ->where('port', $port)
            ->first();
        if ($alloc === null) {
            $alloc = new Allocation();
            $alloc->node_id = $node->id;
            $alloc->ip = '127.0.0.1';
            $alloc->ip_alias = 'seed.itest.example.invalid';
            $alloc->port = $port;
            $alloc->save();
        }
        $allocations[] = $alloc;
    }

    // Pick a seeded egg that preferably has at least one editable variable.
    $egg = Egg::query()
        ->whereHas('variables', function ($q) {
            $q->where('user_viewable', true)->where('user_editable', true);
        })
        ->with('variables')
        ->first();
    if ($egg === null) {
        $egg = Egg::query()->with('variables')->first();
    }
    if ($egg === null) {
        fwrite(STDERR, "No seeded eggs found in database.\n");
        exit(1);
    }

    $dockerImages = is_array($egg->docker_images) ? $egg->docker_images : [];
    $dockerImage = count($dockerImages) > 0
        ? (string) array_values($dockerImages)[0]
        : 'ghcr.io/pterodactyl/yolks:java_21';

    $server = Server::query()->where('external_id', 'itest-seed-server-1')->first();
    if ($server === null) {
        $uuid = (string) Str::uuid();
        $server = new Server();
        $server->external_id = 'itest-seed-server-1';
        $server->uuid = $uuid;
        $server->uuidShort = substr($uuid, 0, 8);
        $server->node_id = $node->id;
        $server->name = 'itest-seed-server';
        $server->description = 'Seeded server for pydactyl integration tests';
        $server->status = null;
        $server->skip_scripts = false;
        $server->owner_id = $user->id;
        $server->memory = 512;
        $server->swap = 0;
        $server->disk = 2048;
        $server->io = 500;
        $server->cpu = 100;
        $server->oom_disabled = true;
        $server->allocation_id = $allocations[0]->id;
        if (Schema::hasColumn('servers', 'nest_id') && isset($egg->nest_id)) {
            $server->nest_id = $egg->nest_id;
        }
        $server->egg_id = $egg->id;
        $server->startup = $egg->startup ?: 'echo hello';
        $server->image = $dockerImage;
        $server->allocation_limit = 5;
        $server->database_limit = 2;
        $server->backup_limit = 2;
        $server->installed_at = now();
        $server->save();

        // Bind primary allocation to the seeded server.
        $allocations[0]->server_id = $server->id;
        $allocations[0]->save();

        foreach ($egg->variables as $var) {
            $sv = new ServerVariable();
            $sv->server_id = $server->id;
            $sv->variable_id = $var->id;
            $sv->variable_value = (string) ($var->default_value ?? '');
            $sv->save();
        }
    }

    $editableVar = null;
    foreach ($egg->variables as $var) {
        if ($var->user_viewable && $var->user_editable) {
            $editableVar = [
                'env_variable' => $var->env_variable,
                'default_value' => (string) ($var->default_value ?? ''),
                'rules' => (string) ($var->rules ?? ''),
            ];
            break;
        }
    }

    $seed = [
        'location_id' => $location->id,
        'location_short' => $location->short,
        'node_id' => $node->id,
        'node_name' => $node->name,
        'allocation_id' => $allocations[0]->id,
        'extra_allocation_ids' => [$allocations[1]->id, $allocations[2]->id],
        'egg_id' => $egg->id,
        'nest_id' => isset($egg->nest_id) ? $egg->nest_id : null,
        'docker_image' => $dockerImage,
        'server_id' => $server->id,
        'server_uuid' => $server->uuid,
        'server_identifier' => $server->uuidShort,
        'server_external_id' => $server->external_id,
        'server_name' => $server->name,
        'server_description' => $server->description,
        'editable_variable' => $editableVar,
    ];
}

$output = [
    'panel_version' => (string) config('app.version', 'unknown'),
    'admin_user_id' => $user->id,
    'admin_email' => $user->email,
    'admin_username' => $user->username,
    'app_api_key' => $fullAppKey,
    'client_api_key' => $fullClientKey,
    'seed' => $seed,
];

echo '__PYDACTYL_BOOTSTRAP_JSON__' . json_encode($output) . "\n";
