// Sample for testing: valid Java syntax, but deliberately insecure.
// Later sprints use it to check the Security Agent (SQL injection, hardcoded password).
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.ResultSet;
import java.sql.Statement;

public class UserService {
    private static final String DB_PASSWORD = "admin123";

    public boolean userExists(String name) throws Exception {
        Connection conn = DriverManager.getConnection("jdbc:mysql://localhost/app", "root", DB_PASSWORD);
        Statement st = conn.createStatement();
        ResultSet rs = st.executeQuery("SELECT * FROM users WHERE name = '" + name + "'");
        return rs.next();
    }
}
