import java.security.MessageDigest;
import java.sql.Connection;
import java.sql.Statement;

public class Calculs {
    private static final String PASSWORD = "admin123";

    public static int somme(int[] valeurs) {
        int total = 0;
        for (int i = 0; i < valeurs.length; i++) {
            total = total + valeurs[i];
        }
        return total;
    }

    public static void lister(String dossier) throws Exception {
        Runtime.getRuntime().exec("ls " + dossier);
    }

    public static void chercher(Connection connexion, String nom) throws Exception {
        Statement requete = connexion.createStatement();
        requete.executeQuery("SELECT * FROM clients WHERE nom = '" + nom + "'");
    }

    public static byte[] hacher(String texte) throws Exception {
        return MessageDigest.getInstance("MD5").digest(texte.getBytes());
    }
}
