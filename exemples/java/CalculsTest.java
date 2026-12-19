import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

public class CalculsTest {
    @Test
    void sommeDeTroisNombres() {
        assertEquals(6, Calculs.somme(new int[] {1, 2, 3}));
    }

    @Test
    void sommeVide() {
        assertEquals(0, Calculs.somme(new int[] {}));
    }
}
