<?php

use PHPUnit\Framework\TestCase;

require_once __DIR__ . '/Calculs.php';

final class CalculsTest extends TestCase
{
    public function testSommeDeTroisNombres(): void
    {
        $this->assertSame(6, calculerSomme([1, 2, 3]));
    }

    public function testSommeVide(): void
    {
        $this->assertSame(0, calculerSomme([]));
    }
}
