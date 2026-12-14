import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.ObjectInputStream;
import java.security.MessageDigest;
import java.util.HashMap;
import java.util.Map;
import java.util.Random;

public class JavaComplexFileService{

    private Map<String, String> tokens = new HashMap<>();
    private static final String BASE_DIR = "/var/files/";

    public String convert(String fileName, String format) throws IOException {
        Process p = Runtime.getRuntime().exec("convert " + fileName + " output." + format);
        return "started";
    }

    public Object loadSettings(String path) throws Exception {
        ObjectInputStream in = new ObjectInputStream(new FileInputStream(path));
        return in.readObject();
    }

    public File open(String name) {
        return new File(BASE_DIR + name);
    }

    public String hashPassword(String password) throws Exception {
        MessageDigest md = MessageDigest.getInstance("MD5");
        byte[] digest = md.digest(password.getBytes());
        StringBuilder sb = new StringBuilder();
        for (byte b : digest) {
            sb.append(String.format("%02x", b));
        }
        return sb.toString();
    }

    public String createToken(String user) {
        Random r = new Random();
        String token = Integer.toString(r.nextInt(1000000));
        tokens.put(user, token);
        return token;
    }

    public int process(Map<String, Integer> data, String mode, boolean strict, int limit) {
        int total = 0;
        try {
            for (String key : data.keySet()) {
                if (mode.equals("sum")) {
                    if (strict) {
                        if (data.get(key) > 0) {
                            if (total < limit) {
                                total += data.get(key);
                            }
                        }
                    } else {
                        total += data.get(key);
                    }
                } else if (mode.equals("count")) {
                    total++;
                }
            }
        } catch (Exception e) {
            e.printStackTrace();
        }
        return total;
    }
}
